"""Restart the worker at real transaction boundaries. Never use a live mailbox."""

import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest
from test_api import RUNS, submit
from test_gmail import ADDRESS, BOX
from test_graph import CLARIFY, TOTAL, plan
from test_replies import metadata

from analyst.gmail import outbox, replies, senders
from analyst.gmail.auth import MailError
from analyst.gmail.runtime import GmailRuntime
from analyst.sandbox import containers
from analyst.services import mail, requests
from analyst.storage.db import connect
from analyst.workers.analysis import claim, recover

pytest_plugins = ["test_graph", "test_intake", "test_replies"]


def crash(work, run, boundary):
    child = subprocess.run(
        [
            sys.executable,
            str(Path(__file__).with_name("crash_worker.py")),
            str(work.store.db.parent),
            boundary,
            run,
        ],
        timeout=120,
        capture_output=True,
    )
    assert child.returncode == 86, (child.stdout, child.stderr)
    with connect(work.store.db) as db:
        db.execute("UPDATE jobs SET lease_until=0 WHERE run_id=?", (run,))


def test_restart_after_calculation_commit(api, harness):
    work, _, prompts, jobs = harness
    _, run = submit(api)
    crash(work, run, "execute")
    recover(work.store.db)
    recover(work.store.db)
    assert api.get(RUNS + "/" + run).json()["status"] == "queued"
    result = work.process()
    assert result["status"] == "completed" and result["outputs"][0]["preview"] == [
        {"sum_count": 131}
    ]
    assert result["model_calls"] == 1 and not prompts and not jobs
    assert work.process() is None
    with connect(work.store.db) as db:
        assert db.execute("SELECT count(*) FROM attempts").fetchone()[0] == 2


@pytest.mark.parametrize("boundary", ["plan", "attempt"])
def test_restart_with_unconfirmed_effect(api, harness, boundary):
    work, _, prompts, jobs = harness
    _, run = submit(api)
    crash(work, run, boundary)
    recover(work.store.db)
    assert api.get(RUNS + "/" + run).json()["status"] == "interrupted"
    assert work.process() is None and not prompts and not jobs
    with connect(work.store.db) as db:
        assert not db.execute(
            "SELECT 1 FROM attempts WHERE status='running'"
        ).fetchone()
        if boundary == "attempt":
            assert (
                db.execute(
                    "SELECT count(*) FROM attempts WHERE error_code='interrupted'"
                ).fetchone()[0]
                == 1
            )


def test_recover_waiting_and_answer(api, harness):
    work, plans, prompts, jobs = harness
    plans.extend([CLARIFY, plan(TOTAL)])
    chat, run = submit(api)
    assert work.process()["status"] == "waiting"
    with connect(work.store.db) as db:
        # Crash between the checkpoint interrupt and the application's finish transaction.
        db.execute("DELETE FROM messages WHERE role='clarification'")
        db.execute("UPDATE jobs SET state='running',lease_until=0")
    recover(work.store.db)
    assert work.process()["status"] == "waiting"
    requests.resume(work.store.db, chat.split("/")[-1], run, "count")
    assert claim(work.store.db) == run
    with connect(work.store.db) as db:
        db.execute("UPDATE jobs SET lease_until=0")
    recover(work.store.db)
    assert work.process()["status"] == "completed"
    assert len(prompts) == 2 and jobs == ["inspect_file", "aggregate"]


def test_cleanup_only_owned_expired_containers(api, work, monkeypatch):
    _, run = submit(api)
    assert claim(work.store.db) == run
    token = containers.reserve(work.store.db, run)
    calls = []

    def docker(*args):
        calls.append(args)
        if args[0] == "ps":
            assert "label=" + containers.LABEL + "=" + token in args
            return "a" * 64 + " analyst-" + token

    monkeypatch.setattr(containers, "docker", docker)
    containers.cleanup(work.store.db)
    assert not calls
    with connect(work.store.db) as db:
        db.execute("UPDATE jobs SET lease_until=0")
    monkeypatch.setattr(
        containers, "docker", lambda *args: "a" * 64 + " analyst-unrelated"
    )
    containers.cleanup(work.store.db)
    monkeypatch.setattr(containers, "docker", docker)
    containers.cleanup(work.store.db)
    containers.cleanup(work.store.db)
    assert len(calls) == 2 and calls[1] == ("rm", "--force", "a" * 64)


def test_verify_uncertain_then_restart_delivery(
    store, completed, gmail, harness, monkeypatch
):
    work, *_ = harness
    cfg = work.settings
    cfg.gmail_sending = cfg.gmail_auto_reply = True

    @contextmanager
    def session(*args, **kwargs):
        yield BOX, gmail

    monkeypatch.setattr(mail, "session", session)
    gmail.send_reply.side_effect = TimeoutError
    with pytest.raises(MailError, match="send_uncertain"):
        replies.deliver(store, gmail, BOX, completed)
    marker = outbox.lookup(store.db, completed)["reply_id"]
    with connect(store.db) as db:
        db.execute("UPDATE gmail_replies SET verify_after=0")
        db.execute("UPDATE jobs SET deliver=1,delivery_lease=0")
    gmail.sent_matches.return_value = [{"id": "sent1"}]
    gmail.headers.side_effect = [
        metadata(
            "sent1",
            From=BOX,
            To=ADDRESS,
            **{"X-Analyst-Reply-ID": marker, "In-Reply-To": "<first@test>"},
        ),
        metadata(**{"Message-ID": "<first@test>"}),
    ]
    assert mail.reconcile_one(store, cfg)
    assert not mail.reconcile_one(store, cfg)
    assert outbox.lookup(store.db, completed)["status"] == "sent"
    assert GmailRuntime(cfg, store).deliver_one()
    assert not GmailRuntime(cfg, store).deliver_one()
    gmail.send_reply.assert_called_once()


def test_unmatched_and_revoked_remain_unsent(
    store, completed, gmail, harness, monkeypatch
):
    work, *_ = harness
    req = outbox.request(store.db, BOX, completed)
    outbox.reserve(store.db, req, "<marker@test>")

    @contextmanager
    def session(*args, **kwargs):
        yield BOX, gmail

    monkeypatch.setattr(mail, "session", session)
    gmail.sent_matches.return_value = []
    with connect(store.db) as db:
        db.execute("UPDATE gmail_replies SET verify_after=0")
    assert mail.reconcile_one(store, work.settings)
    assert not mail.reconcile_one(store, work.settings)
    with connect(store.db) as db:
        db.execute("UPDATE gmail_replies SET verify_after=0")
    senders.change(store.db, BOX, ADDRESS, allow=False)
    assert not mail.reconcile_one(store, work.settings)
    assert outbox.lookup(store.db, completed)["status"] == "uncertain"
    gmail.send_reply.assert_not_called()


def test_legacy_interruption_recovers_finished_checkpoint(api, harness):
    work, plans, prompts, jobs = harness
    plans.append(plan(TOTAL))
    _, run = submit(api)
    expected = work.process()
    with connect(work.store.db) as db:
        db.execute("UPDATE jobs SET state='interrupted',error='legacy_execution'")
        db.execute("UPDATE runs SET status='running'")
    recover(work.store.db)
    assert work.process() == expected
    assert len(prompts) == 1 and jobs == ["inspect_file", "aggregate"]


def test_recovery_rejects_changed_output(api, harness):
    work, plans, _, jobs = harness
    plans.append(plan(TOTAL))
    _, run = submit(api)
    result = work.process()
    aid = result["outputs"][0]["artifact_id"]
    (work.store.files / aid).write_bytes(b"changed")
    with connect(work.store.db) as db:
        db.execute("UPDATE jobs SET state='running',lease_until=0")
        db.execute("UPDATE runs SET status='running'")
    recover(work.store.db)
    assert work.process()["status"] == "failed"
    assert api.get("/api/v1/artifacts/" + aid + "/download").status_code == 404
    assert jobs == ["inspect_file", "aggregate"]
