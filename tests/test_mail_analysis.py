"""Real queue, checkpoints and graph with synthetic mail and fixed services."""

import json
from unittest.mock import Mock

import pytest
from test_gmail import ADDRESS, BOX, MESSAGE, PROFILE, delivery, fake, history
from test_graph import CLARIFY, SCRIPT, TOTAL, plan
from test_intake import message, queue, sheet

from analyst.checks.policy import Rule
from analyst.gmail import auth, senders
from analyst.gmail.intake import ingest
from analyst.services import mail as gateway
from analyst.services.analysis import status
from analyst.services.requests import Conflict, enqueue_mail
from analyst.storage.artifacts import StorageError
from analyst.storage.db import connect
from analyst.storage.runs import claim_run

pytest_plugins = ["test_graph", "test_intake"]


@pytest.fixture
def mail(harness, store, monkeypatch):
    monkeypatch.setenv("ANALYST_GMAIL_MAILBOX", BOX)
    queue(store)
    result = ingest(store, BOX, fake(delivery(), message(sheet())))
    return result["ready"][0]


def test_mail_uses_original_request_once(mail, harness, store):
    run, replies, requests, jobs = harness
    replies.append(plan(TOTAL))
    result = run.analyze(mail)
    assert (
        result["run_id"] == mail
        and result["status"] == "completed"
        and result["model_calls"] == 1
    )
    assert run.results(mail)["outputs"][0]["preview"] == [{"sum_count": 131}]
    assert run.process_mail() is None
    with pytest.raises(Conflict):
        run.analyze(mail)
    assert jobs == ["inspect_file", "aggregate"]
    prompt = json.dumps(requests)
    assert "How many tickets?" in prompt
    for text in [
        ADDRESS,
        BOX,
        "private.csv",
        "Ignore the rules",
        "secret-cell",
        "query_files",
        "run_python",
        mail,
    ]:
        assert text not in prompt
    with connect(store.db) as db:
        assert db.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 1
        assert (
            db.execute(
                "SELECT COUNT(*) FROM artifacts WHERE kind='input' AND file_type IN ('csv','xlsx')"
            ).fetchone()[0]
            == 1
        )
        assert (
            db.execute("SELECT analysis_status FROM gmail_intake").fetchone()[0]
            == "completed"
        )
    senders.change(store.db, BOX, ADDRESS, allow=False)
    assert run.results(mail)["status"] == "completed"


def test_revoke_before_claim(mail, harness, store):
    run, _, requests, jobs = harness
    with pytest.raises(Conflict):
        enqueue_mail(store.db, "another@gmail.com", mail)
    assert status(store, mail)["status"] == "staged"
    senders.change(store.db, BOX, ADDRESS, allow=False)
    with pytest.raises(StorageError):
        claim_run(store.db, mail)
    senders.change(store.db, BOX, ADDRESS, allow=True)
    with pytest.raises(Conflict):
        run.analyze(mail)
    assert not requests and not jobs


def test_waiting_not_redispatched(mail, harness, store):
    run, replies, requests, _ = harness
    replies.extend([CLARIFY, plan(TOTAL)])
    assert run.analyze(mail)["status"] == "waiting"
    assert run.process_mail() is None
    with pytest.raises(StorageError):
        claim_run(store.db, mail)
    assert run.resume(mail, "count", gmail=True)["status"] == "completed"
    assert len(requests) == 2


def test_revoked_waiting_request_cannot_resume(mail, harness, store):
    run, replies, requests, _ = harness
    replies.append(CLARIFY)
    run.analyze(mail)
    senders.change(store.db, BOX, ADDRESS, allow=False)
    with pytest.raises(Conflict):
        run.resume(mail, "count", gmail=True)
    assert len(requests) == 1


def test_no_scripts_or_unscoped_rule(mail, harness, store):
    run, replies, _, jobs = harness
    with pytest.raises(StorageError):
        run.analyze(mail, Rule(kind="spikes"))
    assert status(store, mail)["status"] == "staged"
    replies.append(plan(SCRIPT))
    result = run.analyze(mail)
    assert result["error"] == "policy_denied"
    assert jobs == ["inspect_file"] and status(store, mail)["status"] == "failed"


def test_inputs_sealed(mail, harness, store):
    run, _, _, _ = harness
    from sqlite3 import IntegrityError

    with pytest.raises(IntegrityError):
        run.ingest("examples/tickets.csv", mail)
    assert len(list(store.files.iterdir())) == 1


def test_changed_input_stops_before_model(mail, harness, store):
    run, _, requests, jobs = harness
    next(store.files.iterdir()).write_bytes(b"changed")
    assert run.analyze(mail)["status"] == "failed"
    assert run.process_mail() is None
    assert not requests and not jobs


def test_full_poll(harness, store, monkeypatch):
    run, replies, requests, jobs = harness
    monkeypatch.setenv("ANALYST_GMAIL_MAILBOX", BOX)
    replies.append(plan(TOTAL))
    api = fake(PROFILE, history(MESSAGE), delivery(), delivery(), message(sheet()))
    session = Mock()
    session.return_value.__enter__ = Mock(return_value=api.session)
    session.return_value.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(gateway, "AuthorizedSession", session)
    monkeypatch.setattr(auth, "load", lambda box: Mock())
    summary = gateway.poll(store, run.settings)
    result = run.process_mail()
    assert summary["ready"] == [result["run_id"]]
    assert result["status"] == "completed"
    assert len(requests) == 1 and len(jobs) == 2


def test_revoke_during_run(mail, harness, store, monkeypatch):
    from analyst.models.gemini import Gemini

    run, _, _, _ = harness

    async def revoke(self, instruction, context, schema):
        senders.change(store.db, BOX, ADDRESS, allow=False)
        return CLARIFY

    monkeypatch.setattr(Gemini, "generate", revoke)
    result = run.analyze(mail)
    assert result["status"] == "failed"
    with connect(store.db) as db:
        assert tuple(
            db.execute("SELECT status,analysis_status FROM gmail_intake").fetchone()
        ) == ("cancelled", "failed")
        assert db.execute("SELECT status FROM runs").fetchone()[0] == "failed"
    assert status(store, mail)["status"] == "cancelled"
