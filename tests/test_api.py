"""HTTP contract and restart safety with no live providers."""

import json
import time
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from test_gmail import ADDRESS, BOX, delivery, fake
from test_graph import CLARIFY, SCRIPT, TOTAL, plan
from test_intake import message, queue, sheet

from analyst.api.main import create_app
from analyst.auth import operator_token
from analyst.config import Settings
from analyst.gmail import auth
from analyst.gmail.intake import ingest
from analyst.gmail.main import command, parser
from analyst.storage.db import connect
from analyst.workers.analysis import claim, recover

pytest_plugins = ["test_graph", "test_intake"]
BASE = "/api/v1"
CHATS = BASE + "/conversations"
RUNS = BASE + "/analyses"
ADMIN = BASE + "/admin"
CSV = ("private.csv", b"count\n131\n", "text/csv")


def upload(api):
    response = api.post(CHATS)
    assert response.status_code == 201
    chat = CHATS + "/" + response.json()["id"]
    response = api.post(chat + "/attachments", files={"file": CSV})
    assert response.status_code == 201
    return chat, {
        "text": "How many tickets?",
        "attachment_ids": [response.json()["id"]],
    }


def submit(api):
    chat, payload = upload(api)
    response = api.post(chat + "/messages", json=payload)
    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    return chat, response.json()["run_id"]


def test_configuration(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    cfg = Settings(_env_file=None, api_token=None)
    token = operator_token(cfg)
    assert len(token) >= 32 and token == operator_token(cfg)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, max_artifact_bytes=0)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, api_token="too-short")


def test_bearer_and_host(api, work):
    assert api.get("/health").json() == {"status": "ok"}
    assert api.get("/docs").status_code == 200
    schema = api.get("/openapi.json").json()
    assert (
        CHATS in schema["paths"]
        and "HTTPBearer" in schema["components"]["securitySchemes"]
    )
    assert api.get(CHATS, headers={"Host": "unknown.example"}).status_code == 400
    assert api.get(CHATS, headers={"Authorization": "Bearer wrong"}).status_code == 401
    api.headers.pop("Authorization")
    assert api.post(CHATS).status_code == 401
    assert api.get(ADMIN + "/senders").status_code == 404
    assert api.get(RUNS).status_code == 401
    assert work.store.db.is_file()


def test_validate_uploads_and_scope(api, work, capsys):
    chat, payload = upload(api)
    other = CHATS + "/" + api.post(CHATS).json()["id"]
    assert api.post(other + "/messages", json=payload).status_code == 404
    for bad in (
        {"text": "no files"},
        dict(payload, path="secret"),
        dict(payload, attachment_ids=payload["attachment_ids"] * 2),
    ):
        assert api.post(chat + "/messages", json=bad).status_code == 422
    for data in (
        ("file.exe", b"x", "text/csv"),
        ("test.csv", b"header\nbad,bad", "text/csv"),
    ):
        assert api.post(chat + "/attachments", files={"file": data}).status_code == 422
    assert (
        api.post(
            chat + "/attachments", headers={"Content-Length": str(20 * 1024 * 1024)}
        ).status_code
        == 413
    )
    assert "private.csv" not in api.get(chat + "/attachments").text
    assert "private.csv" not in capsys.readouterr().err
    (work.store.db.parent / "uploads" / payload["attachment_ids"][0]).write_bytes(
        b"count\n999\n"
    )
    assert api.post(chat + "/messages", json=payload).status_code == 422
    assert api.get(RUNS).json() == []


def test_no_key_no_run(api, work):
    chat, payload = upload(api)
    api.app.state.runtime.settings.gemini_api_key = None
    assert api.post(chat + "/messages", json=payload).status_code == 503
    assert not list(work.store.files.iterdir())


def test_trace_reads_only_matching_scripts_and_approved_metadata(api, harness):
    work, replies, prompts, jobs = harness
    chat, payload = upload(api)
    payload["allow_code"] = True
    key = api.post(chat + "/messages", json=payload).json()["run_id"]
    path = f"{RUNS}/{key}/trace"
    assert api.get(path).json()["state"] == "queued"
    sql = "SELECT median(count) FROM data0"
    replies.extend([plan(SCRIPT), {"source": sql}])
    work.process(key)
    meta = api.get(path).json()
    assert meta["files"][0]["sheets"][0]["rows"] == 9
    assert meta["plans"][0]["steps"][0]["tool"] == "query_files"
    assert sql not in json.dumps(meta) and "secret-cell" not in json.dumps(meta)
    inspect, script = meta["attempts"]
    url = path + "/scripts/" + script["attempt_id"]
    assert api.get(url).json() == {"language": "sql", "source": sql}
    assert api.get(path + "/scripts/" + inspect["attempt_id"]).status_code == 404
    _, other = submit(api)
    assert api.get(url.replace(key, other)).status_code == 404
    assert api.get(url, headers={"Authorization": "Bearer invalid"}).status_code == 401
    assert len(prompts) == 2 and jobs == ["inspect_file", sql]


def test_keyless_local_clarification_skips_queued_model_job(api, harness, monkeypatch):
    work, _, prompts, jobs = harness
    _, prior = submit(api)
    api.app.state.runtime.settings.gemini_api_key = None
    monkeypatch.setenv("GEMINI_API_KEY", "")
    chat, payload = upload(api)
    payload["text"] = "Plot paid by invoice_id as a line chart."
    run = api.post(chat + "/messages", json=payload).json()["run_id"]
    waiting = work.process()
    assert waiting["run_id"] == run and waiting["status"] == "waiting"
    assert all(
        name in waiting["question"] for name in ("paid", "invoice_id", "date", "count")
    )
    answer = {"text": "count by date", "answer_to": run}
    assert api.post(chat + "/messages", json=answer).status_code == 202
    result = work.process()
    assert result["status"] == "completed" and result["model_calls"] == 0
    assert jobs == ["inspect_file", "chart"] and not prompts
    path = f"{RUNS}/{run}/events"
    stream = api.get(path).text
    assert api.get(path).text == stream
    rows = [
        json.loads(line[6:])
        for line in stream.splitlines()
        if line.startswith("data: ")
    ]
    assert all(row["model_calls"] == 0 for row in rows)
    assert [r["reason"] for r in rows if r["event"] == "route.local"] == [
        "local_match"
    ] * 2
    assert next(r for r in rows if r["event"] == "execute.started")["tool"] == "chart"
    assert (
        next(r for r in rows if r["event"] == "execute.completed")["duration_ms"] >= 0
    )
    assert not prompts and "invoice_id" not in stream and "private.csv" not in stream
    assert api.get(RUNS + "/" + prior).json()["status"] == "queued"


def test_web_progress_resume_result_and_download(api, harness):
    work, replies, requests, jobs = harness
    replies.extend([CLARIFY, plan(TOTAL)])
    chat, run = submit(api)
    path = RUNS + "/" + run
    assert not jobs and not requests
    assert api.get(path).json()["status"] == "queued"
    assert api.get(path + "/results").status_code == 409
    assert work.process()["status"] == "waiting"
    answer = {"text": "count", "answer_to": run}
    assert (
        api.post(chat + "/messages", json=dict(answer, allow_code=True)).status_code
        == 422
    )
    assert (
        api.post(CHATS + "/" + str(uuid4()) + "/messages", json=answer).status_code
        == 409
    )
    assert api.post(chat + "/messages", json=answer).status_code == 202
    assert api.post(chat + "/messages", json=answer).status_code == 409
    assert work.process()["status"] == "completed"
    assert work.process() is None
    assert [r["role"] for r in api.get(chat).json()["messages"]] == [
        "request",
        "clarification",
        "answer",
    ]
    assert api.get(CHATS).json()[0]["channel"] == "web"
    api.post(CHATS)
    assert api.get(CHATS + "/recent").json() == [
        {
            "id": chat.split("/")[-1],
            "title": api.get(chat).json()["messages"][0]["content"],
        }
    ]
    assert api.get(RUNS).json()[0]["run_id"] == run
    assert api.get(path + "/evidence").json() == []
    # An ordinary aggregate has no independent calculation evidence.
    assert api.get(path + "/report").status_code == 422
    stream = api.get(path + "/events")
    assert stream.headers["content-type"].startswith("text/event-stream")
    assert (
        "event: inspect.started" in stream.text
        and "event: analysis.completed" in stream.text
    )
    assert "How many tickets?" not in stream.text
    assert "event: route.model" in stream.text and '"model_calls": 2' in stream.text
    assert "secret-cell" not in stream.text and "Which column" not in stream.text
    cursor = stream.text.splitlines()[0].split()[-1]
    assert (
        "id: " + cursor + "\n"
        not in api.get(path + "/events", headers={"Last-Event-ID": cursor}).text
    )
    assert api.get(path + "/events", headers={"Last-Event-ID": "-1"}).status_code == 422
    output = api.get(path + "/results").json()["outputs"][0]
    assert output["preview"] == [{"sum_count": 131}]
    aid = output["artifact_id"]
    download = BASE + "/artifacts/" + aid + "/download"
    assert api.get(download).content == b"PAR1xxxxPAR1"
    assert work.store.verify(UUID(run), UUID(aid)).kind == "verified"
    (work.store.files / aid).write_bytes(b"changed")
    assert api.get(download).status_code == 422


def test_quarantine(api, harness):
    work, replies, _, _ = harness
    replies.extend([plan(SCRIPT), {"source": "SELECT median(count) FROM data0"}])
    chat, data = upload(api)
    api.post(chat + "/messages", json=dict(data, allow_code=True)).raise_for_status()
    result = work.process()
    for item in work.store.files.iterdir():
        assert (
            api.get(BASE + "/artifacts/" + item.name + "/download").status_code == 404
        )
    assert result["outputs"][0]["candidate"]


def test_gmail_admin_limits(api, harness, store, monkeypatch):
    work, replies, _, jobs = harness
    monkeypatch.setattr(
        auth, "load", lambda *_: pytest.fail("unexpected Google request")
    )
    queue(store)
    run = ingest(store, BOX, fake(delivery(), message(sheet())))["ready"][0]
    path = RUNS + "/" + run
    state = api.get(path).json()
    assert state["status"] == "staged"
    chat = CHATS + "/" + state["conversation_id"]
    assert api.get(chat).json()["channel"] == "gmail"
    assert api.get(chat + "/attachments").json()[0]["run_id"] == run
    assert api.post(chat + "/attachments", files={"file": CSV}).status_code == 404
    assert api.post(path + "/start", json={}).status_code == 404
    command(parser().parse_args(["start", run]), work.settings, store)
    with pytest.raises(auth.MailError, match="send_disabled"):
        command(parser().parse_args(["send", run]), work.settings, store)
    command(parser().parse_args(["revoke", ADDRESS]), work.settings, store)
    assert api.get(path).json()["status"] == "cancelled"
    assert work.process() is None and not jobs


def test_lifespan_recovers_queued_job(api, harness):
    work, replies, _, jobs = harness
    replies.append(plan(TOTAL))
    _, run = submit(api)
    assert claim(work.store.db) == run
    assert claim(work.store.db) is None
    with connect(work.store.db) as db:
        db.execute("UPDATE jobs SET lease_until=0")
    app = create_app(work.settings)
    with TestClient(app, headers=dict(api.headers)) as resumed:
        end = time.monotonic() + 30
        while time.monotonic() < end:
            if resumed.get(RUNS + "/" + run).json()["status"] == "completed":
                break
            time.sleep(0.1)
        else:
            pytest.fail("The worker did not complete")
    assert jobs == ["inspect_file", "aggregate"]
    assert all(task.done() for task in app.state.runtime.tasks)


def test_interrupted_execution_is_not_replayed(api, work):
    _, run = submit(api)
    assert claim(work.store.db) == run
    with connect(work.store.db) as db:
        db.execute("UPDATE jobs SET lease_until=0")
        db.execute("UPDATE runs SET status='running'")
    recover(work.store.db)
    assert api.get(RUNS + "/" + run).json()["status"] == "interrupted"
    assert claim(work.store.db) is None


def test_lifespan_mail_opt_in(work, monkeypatch):
    import asyncio
    from threading import Event

    from analyst.gmail.runtime import GmailRuntime
    from analyst.services import mail

    polls = []
    called = Event()

    def poll(store, settings, *, auto_reply):
        polls.append(auto_reply)
        called.set()

    monkeypatch.setattr(mail, "poll", poll)
    cfg = work.settings
    cfg.gmail_polling = True
    cfg.gmail_sending = False
    cfg.gmail_auto_reply = True
    with TestClient(create_app(cfg)) as client:
        assert not called.is_set()
        assert client.get("/health").status_code == 200

    async def check():
        runtime = GmailRuntime(cfg, work.store)
        runtime.start()
        try:
            assert await asyncio.to_thread(called.wait, 5)
        finally:
            await runtime.close()

    asyncio.run(check())
    assert polls == [False]


def test_migrate_mail_without_dispatch(tmp_path):
    from analyst.storage.db import MIGRATIONS, migrate

    path = tmp_path / "existing.sqlite"
    run = str(uuid4())
    with connect(path) as db:
        for migration in sorted(MIGRATIONS.glob("*.sql"))[:9]:
            db.executescript(migration.read_text(encoding="utf-8"))
        db.execute("PRAGMA user_version=9")
        db.execute("INSERT INTO gmail_sync VALUES(?, '52',1)", (BOX,))
        db.execute(
            "INSERT INTO gmail_messages(mailbox,message_id,thread_id) VALUES(?,'m1','t1')",
            (BOX,),
        )
        db.execute("INSERT INTO gmail_approved_senders VALUES(?,?,1)", (BOX, ADDRESS))
        db.execute("INSERT INTO runs VALUES(?,'completed',CURRENT_TIMESTAMP)", (run,))
        db.execute(
            """INSERT INTO gmail_intake(mailbox,message_id,sender,status,question,run_id,analysis_status)
                   VALUES(?,'m1',?,'ready','How many?',?,'completed')""",
            (BOX, ADDRESS, run),
        )
        db.execute(
            """INSERT INTO gmail_replies(run_id,mailbox,message_id,reply_id,status,provider_id)
                   VALUES(?,?,'m1','reply','sent','sent1')""",
            (run, BOX),
        )
    migrate(path)
    migrate(path)
    with connect(path) as db:
        assert [
            tuple(r) for r in db.execute("SELECT run_id,state,deliver FROM jobs")
        ] == [(run, "completed", 0)]
        assert db.execute("SELECT content FROM messages").fetchone()[0] == "How many?"
        assert (
            db.execute("SELECT address FROM gmail_approved_senders").fetchone()[0]
            == ADDRESS
        )
        assert (
            db.execute("SELECT provider_id FROM gmail_replies").fetchone()[0] == "sent1"
        )
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_mail_is_bound_to_its_account(work, store):
    queue(store)
    run = ingest(store, BOX, fake(delivery(), message(sheet())), queue=True)["ready"][0]
    assert claim(store.db, mailbox="other@gmail.com") is None
    assert claim(store.db, mailbox=BOX) == run


def test_manual_poll_and_status(api, monkeypatch, harness, store):
    from contextlib import contextmanager

    from google.oauth2.credentials import Credentials
    from test_gmail import MESSAGE, PROFILE, history

    from analyst.services import mail

    work, replies, _, _ = harness
    replies.append(plan(TOTAL))
    gmail = fake(
        PROFILE, PROFILE, history(MESSAGE), delivery(), delivery(), message(sheet())
    )
    gmail.session.credentials = Credentials("mock", scopes=[auth.READ, auth.SEND])

    @contextmanager
    def session(settings, *, read, send=False):
        assert not send
        yield BOX, gmail

    monkeypatch.setattr(mail, "session", session)
    connection = command(parser().parse_args(["status"]), work.settings, store)
    assert connection == {
        "read": True,
        "connected": True,
        "send_consent": True,
        "sending_enabled": False,
        "polling": False,
    }
    summary = command(parser().parse_args(["poll", "queue"]), work.settings, store)
    assert summary["approved_requests"] == 1
    run = summary["ready"][0]
    assert work.process_mail(run)["status"] == "completed"
    preview = command(parser().parse_args(["preview", run]), work.settings, store)
    assert preview["to"] == ADDRESS and preview["status"] == "unsent"
    assert "131" in preview["body"]
    with connect(store.db) as db:
        assert db.execute("SELECT deliver FROM jobs").fetchone()[0] == 0
    gmail.session.post.assert_not_called()


def test_recovery_and_claim_are_scoped_to_channel(api, store):
    _, web = submit(api)
    queue(store)
    gmail = ingest(store, BOX, fake(delivery(), message(sheet())), queue=True)["ready"][
        0
    ]
    assert claim(store.db, web, mailbox=BOX) is None
    assert claim(store.db, gmail) is None
    assert claim(store.db, mailbox=BOX) == gmail
    assert claim(store.db) == web
    with connect(store.db) as db:
        db.execute("UPDATE jobs SET lease_until=0")
    recover(store.db, mailbox="other@gmail.com")
    assert claim(store.db) is None
    recover(store.db)
    assert claim(store.db) == web
    assert claim(store.db, mailbox=BOX) is None
    recover(store.db, mailbox=BOX)
    assert claim(store.db, mailbox=BOX) == gmail


def test_simultaneous_workers(api, store, harness, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from analyst.models.gemini import Gemini

    work, _, _, jobs = harness
    _, web = submit(api)
    queue(store)
    gmail = ingest(store, BOX, fake(delivery(), message(sheet())), queue=True)["ready"][
        0
    ]
    barrier = Barrier(2, timeout=15)

    async def generate(*args):
        barrier.wait()
        return plan(TOTAL)

    monkeypatch.setattr(Gemini, "generate", generate)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(work.process), pool.submit(work.process_mail)]
        results = [future.result() for future in futures]
    assert [r["run_id"] for r in results] == [web, gmail]
    assert all(r["status"] == "completed" for r in results)
    assert jobs.count("aggregate") == 2
    assert not work.process() and not work.process_mail()
