"""Real queue, checkpoints and graph with synthetic mail and fixed services."""

import json
from unittest.mock import Mock
from uuid import UUID

import pytest
from test_gmail import ADDRESS, BOX, MESSAGE, PROFILE, delivery, fake, history
from test_graph import CLARIFY, SCRIPT, TOTAL, plan
from test_intake import message, queue, sheet

from analyst.gmail import auth, commands, senders
from analyst.gmail.analysis import ready, staged
from analyst.gmail.intake import ingest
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
    result = run("gmail", "analyze", "--run-id", mail)
    assert result == {
        "analyses": [{"run_id": mail, "status": "completed", "model_calls": 1}]
    }
    assert run("status", mail)["outputs"][0]["preview"] == [{"sum_count": 131}]
    assert run("gmail", "analyze") == {"analyses": []}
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
    assert run("status", mail)["status"] == "completed"


def test_revoke_before_claim(mail, harness, store):
    run, _, requests, jobs = harness
    assert ready(store.db, "another@gmail.com") == []
    assert ready(store.db, BOX) == [mail]
    senders.change(store.db, BOX, ADDRESS, allow=False)
    with pytest.raises(StorageError):
        claim_run(store.db, mail)
    senders.change(store.db, BOX, ADDRESS, allow=True)
    assert run("gmail", "analyze") == {"analyses": []}
    assert not requests and not jobs


def test_waiting_not_redispatched(mail, harness, store):
    run, replies, requests, _ = harness
    replies.extend([CLARIFY, plan(TOTAL)])
    assert run("gmail", "analyze")["analyses"][0]["status"] == "waiting"
    assert run("gmail", "analyze")["analyses"] == []
    with pytest.raises(StorageError):
        claim_run(store.db, mail)
    assert run("resume", mail, "count")["status"] == "completed"
    assert len(requests) == 2


def test_revoked_waiting_request_cannot_resume(mail, harness, store):
    run, replies, requests, _ = harness
    replies.append(CLARIFY)
    run("gmail", "analyze")
    senders.change(store.db, BOX, ADDRESS, allow=False)
    run("resume", mail, "count", code=1)
    assert len(requests) == 1


def test_no_scripts_or_unscoped_rule(mail, harness, store):
    run, replies, _, jobs = harness
    run("gmail", "analyze", "--check", "sum", "--column", "count", code=1)
    assert ready(store.db, BOX) == [mail]
    replies.append(plan(SCRIPT))
    result = run("gmail", "analyze", code=1)["analyses"][0]
    assert result["error"] == "policy_denied"
    assert jobs == ["inspect_file"] and not ready(store.db, BOX)


def test_inputs_sealed(mail, harness, store):
    run, _, _, _ = harness
    run("ingest", "examples/tickets.csv", "--run-id", mail, code=1)
    assert len(staged(store.db, BOX, mail, None)["inputs"]) == 1
    assert len(list(store.files.iterdir())) == 1


def test_changed_input_stops_before_model(mail, harness, store):
    run, _, requests, jobs = harness
    next(store.files.iterdir()).write_bytes(b"changed")
    assert run("gmail", "analyze", code=1)["analyses"][0]["status"] == "failed"
    assert not ready(store.db, BOX, UUID(mail))
    assert not requests and not jobs


def test_full_poll(harness, store, monkeypatch):
    run, replies, requests, jobs = harness
    monkeypatch.setenv("ANALYST_GMAIL_MAILBOX", BOX)
    replies.append(plan(TOTAL))
    api = fake(PROFILE, history(MESSAGE), delivery(), delivery(), message(sheet()))
    session = Mock()
    session.return_value.__enter__ = Mock(return_value=api.session)
    session.return_value.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(commands, "AuthorizedSession", session)
    monkeypatch.setattr(auth, "load", lambda box: Mock())
    result = run("gmail", "process")
    assert result["ready"] == [result["analyses"][0]["run_id"]]
    assert result["analyses"][0]["status"] == "completed"
    assert len(requests) == 1 and len(jobs) == 2


def test_revoke_during_run(mail, harness, store, monkeypatch):
    from analyst.models.gemini import Gemini

    run, _, _, _ = harness

    async def revoke(self, instruction, context, schema):
        senders.change(store.db, BOX, ADDRESS, allow=False)
        return CLARIFY

    monkeypatch.setattr(Gemini, "generate", revoke)
    result = run("gmail", "analyze", code=1)
    assert result["analyses"][0]["status"] == "failed"
    with connect(store.db) as db:
        assert tuple(
            db.execute("SELECT status,analysis_status FROM gmail_intake").fetchone()
        ) == ("cancelled", "failed")
        assert db.execute("SELECT status FROM runs").fetchone()[0] == "failed"
    assert not ready(store.db, BOX)
