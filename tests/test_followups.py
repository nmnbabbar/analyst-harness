"""Conversation boundaries with synthetic Gmail and deterministic model responses."""

from uuid import UUID

import pytest
from test_api import CHATS, RUNS, submit, upload
from test_gmail import ADDRESS, BOX, MESSAGE, PROFILE, delivery, fake, history
from test_graph import CLARIFY, TOTAL, plan
from test_intake import body, message, sheet
from test_replies import metadata

from analyst.gmail import outbox, replies, senders
from analyst.gmail.auth import MailError
from analyst.gmail.intake import ingest
from analyst.gmail.sync import sync
from analyst.services import followups, mail
from analyst.storage.db import connect

pytest_plugins = ["test_graph", "test_intake", "test_replies"]


def receive(store, mid, text, *files, thread="t1", sender=ADDRESS, queue=True):
    item = dict(MESSAGE, id=mid, threadId=thread)
    meta = {**delivery(sender), **item}
    sync(store.db, BOX, fake(PROFILE, history(item), meta))
    content = {**message(*files), **item}
    content["payload"]["parts"][0]["parts"][0]["body"] = body(text.encode())
    return ingest(store, BOX, fake(meta, content), queue=queue)


def test_web_branch_uses_only_parent_and_fresh_budget(api, harness):
    work, plans, prompts, _ = harness
    plans.extend([CLARIFY, plan(TOTAL), plan(TOTAL), plan(TOTAL)])
    chat, parent = submit(api)
    path = chat + "/messages"
    child = {"text": "Now chart it", "parent_run_id": parent}
    assert api.post(path, json=child).status_code == 409
    work.process()
    assert api.post(path, json=child).status_code == 409
    assert api.post(path, json=dict(child, answer_to=parent)).status_code == 422
    api.post(path, json={"text": "count", "answer_to": parent}).raise_for_status()
    original = work.process()
    assert original["model_calls"] == 2
    other, _ = upload(api)
    assert api.post(other + "/messages", json=child).status_code == 404
    for _ in range(2):
        key = api.post(path, json=child).json()["run_id"]
        assert key != parent and work.process()["model_calls"] == 1
        current = api.get(RUNS + "/" + key).json()
        assert current["parent_run_id"] == parent and current["input_version"] == 1
        assert prompts[-1]["history"] == [
            dict(
                request="How many tickets?",
                clarification=CLARIFY["question"],
                answer="count",
            )
        ]
        assert "query_files" not in prompts[-1]["tools"]
        assert "131" not in str(prompts[-1]["history"])
    assert work.results(parent) == original
    versions = api.get(chat).json()["versions"]
    assert len(versions) == 1 and versions[0]["run_id"] == parent
    assert versions[0]["files"] == [{"kind": "csv", "size_bytes": 10}]
    hit = api.post(CHATS + "/search", json={"text": "CHART"}).json()["items"][0]
    assert hit["title"] == "How many tickets?" and hit["snippet"] == "Now chart it"
    with connect(work.store.db) as db:
        aid = followups.selected(db, parent)[0][0]
        assert aid != followups.selected(db, key)[0][0]
    (work.store.files / aid).write_bytes(b"changed")
    assert api.post(path, json=child).status_code == 422


def test_thread_answer_then_followup(api, store, harness, gmail):
    work, plans, prompts, _ = harness
    plans.extend([CLARIFY, plan(TOTAL), plan(TOTAL)])
    key = receive(store, "m1", "How many tickets?", sheet())["ready"][0]
    run = UUID(key)
    assert work.process_mail()["status"] == "waiting"
    cid = api.get(RUNS + "/" + key).json()["conversation_id"]
    blocked = api.post(
        f"{CHATS}/{cid}/messages",
        json={"text": "count", "answer_to": key},
    )
    assert blocked.status_code == 409
    preview = mail.preview(store, work.settings, UUID(key))
    assert preview["kind"] == "clarification" and preview["body"] == CLARIFY["question"]
    assert not preview["attachments"]
    assert replies.deliver(store, gmail, BOX, run)["status"] == "sent"
    assert replies.deliver(store, gmail, BOX, run)["status"] == "already_sent"
    assert receive(
        store, "m2", "count\nOn Monday someone wrote:\n> secret", queue=False
    )["ready"] == [key]
    assert work.process_mail() is None
    assert work.analyze(key)["model_calls"] == 2
    assert prompts[-1]["answer"] == "count"
    assert receive(store, "m2", "count")["ready"] == []
    gmail.headers.return_value = metadata(
        "m2", **{"Message-ID": "<answer@example.org>"}
    )
    assert replies.deliver(store, gmail, BOX, run)["status"] == "sent"
    with pytest.raises(MailError, match="turn_changed"):
        replies.deliver(store, gmail, BOX, run, expected_kind="clarification")
    assert gmail.send_reply.call_count == 2
    assert outbox.lookup(store.db, run, "clarification")["message_id"] == "m1"
    assert outbox.lookup(store.db, run)["message_id"] == "m2"
    child = receive(store, "m3", "Now show the total again")["ready"][0]
    assert child != key and work.process_mail()["model_calls"] == 1
    assert prompts[-1]["history"][0]["answer"] == "count"
    assert api.get(RUNS + "/" + child).json()["parent_run_id"] == key
    assert "secret" not in str(prompts[-1])


@pytest.mark.parametrize(
    "choice,version,data", [("previous", 1, b"count\n1\n"), ("new", 2, b"count\n2\n")]
)
def test_replacement_requires_choice(api, store, harness, choice, version, data):
    work, plans, prompts, _ = harness
    plans.extend([plan(TOTAL), plan(TOTAL)])
    parent = receive(store, "m1", "Total", sheet(b"count\n1\n"))["ready"][0]
    original = work.process_mail()
    run = receive(store, "m2", "Recalculate", sheet(b"count\n2\n"))["waiting"][0]
    assert not work.process_mail() and len(prompts) == 1
    path = RUNS + "/" + run
    question = api.get(path + "/results").json()
    cid = api.get(path).json()["conversation_id"]
    versions = api.get(CHATS + "/" + cid).json()["versions"]
    assert [(v["version"], v["run_id"]) for v in versions] == [(1, parent), (2, run)]
    assert "version 2" in question["question"] and not question["model_calls"]
    assert mail.preview(store, work.settings, UUID(run))["kind"] == "version_question"
    assert receive(store, "m3", "maybe")["rejected"] == ["invalid_version_choice"]
    assert not work.process_mail()
    assert receive(store, "m4", choice)["ready"] == [run]
    assert work.process_mail()["status"] == "completed"
    state = api.get(path).json()
    assert state["input_version"] == version
    assert followups.snapshots(store, state["conversation_id"], run) == [("csv", data)]
    assert work.results(parent) == original
    assert prompts[-1]["request"] == "Recalculate" and len(prompts[-1]["files"]) == 1


def test_unified_search(api, store, harness, monkeypatch):
    from analyst.services import history as records

    search = CHATS + "/search"
    chat, _ = submit(api)
    receive(store, "m1", "Tickets Straße 50%_?", sheet())
    api.post(CHATS)
    assert api.post(search, json={"channel": "other"}).status_code == 422
    assert api.post(search, json={"before": -1}).status_code == 422
    assert (
        api.post(search, json={"text": "STRASSE 50%_"}).json()["items"][0]["channel"]
        == "gmail"
    )
    assert not api.post(search, json={"channel": "web", "text": "%"}).json()["items"]
    monkeypatch.setattr(records, "PAGE_SIZE", 1)
    first = api.post(search, json={"text": "tickets"}).json()
    assert first["items"][0]["channel"] == "gmail"
    submit(api)
    second = api.post(
        search, json={"text": "tickets", "before": first["before"]}
    ).json()
    assert second["items"][0]["id"] == chat.split("/")[-1]
    assert second["before"] is None


def test_scope_and_revocation(store, harness):
    work, plans, prompts, _ = harness
    plans.extend([plan(TOTAL), CLARIFY])
    parent = receive(store, "m1", "Total", sheet())["ready"][0]
    work.process_mail()
    other = "another@gmail.com"
    senders.change(store.db, BOX, other, allow=True)
    assert receive(store, "m2", "again", sender=other)["rejected"] == ["missing_files"]
    assert receive(store, "m3", "again", thread="other")["rejected"] == [
        "missing_files"
    ]
    child = receive(
        store, "m4", "Use the attached file instead", sheet(b"count\n42\n")
    )["ready"][0]
    assert work.process_mail()["status"] == "waiting"
    assert receive(store, "m5", "count", sender=other)["rejected"] == ["missing_files"]
    senders.change(store.db, BOX, ADDRESS, allow=False)
    senders.change(store.db, BOX, ADDRESS, allow=True)
    for key in (parent, child):
        with pytest.raises(MailError):
            outbox.request(store.db, BOX, UUID(key))
    assert receive(store, "m6", "count")["rejected"] == ["missing_files"]
    assert not work.process_mail() and len(prompts) == 2


def test_pending_choice_revocation_and_restart(store, harness):
    from analyst.storage.artifacts import ArtifactStore

    work, plans, prompts, _ = harness
    plans.append(plan(TOTAL))
    receive(store, "m1", "Total", sheet())
    work.process_mail()
    run = receive(store, "m2", "Do not use the new file yet", sheet(b"count\n42\n"))[
        "waiting"
    ][0]
    reopened = ArtifactStore(store.db.parent, store.max_bytes)
    req = outbox.request(reopened.db, BOX, UUID(run))
    assert req.kind == "version_question"
    senders.change(reopened.db, BOX, ADDRESS, allow=False)
    with pytest.raises(MailError):
        outbox.reserve(reopened.db, req, "<expired@example.org>")
    assert receive(reopened, "m3", "previous")["ready"] == []
    assert not work.process_mail() and len(prompts) == 1
