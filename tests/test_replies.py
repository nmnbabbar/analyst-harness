import base64
from email import policy
from email.parser import BytesParser
from unittest.mock import Mock
from uuid import UUID

import pytest
from test_gmail import ADDRESS, BOX, delivery, fake
from test_graph import TOTAL, plan
from test_intake import message, queue, sheet

from analyst.cli import main
from analyst.gmail import auth, outbox, replies, senders
from analyst.gmail.answers import compose
from analyst.gmail.api import Gmail, SendDeclined
from analyst.gmail.auth import MailError
from analyst.gmail.intake import ingest
from analyst.storage.artifacts import StorageError
from analyst.storage.db import connect

pytest_plugins = ["test_graph", "test_intake", "test_gmail"]


@pytest.fixture
def completed(harness, store, monkeypatch):
    run, plans, _, _ = harness
    monkeypatch.setenv("ANALYST_GMAIL_MAILBOX", BOX)
    queue(store)
    thread = ingest(store, BOX, fake(delivery(), message(sheet())))["ready"][0]
    plans.append(plan(TOTAL))
    run("gmail", "analyze")
    return UUID(thread)


def metadata(mid="m1", **fields):
    return {
        "id": mid,
        "threadId": "t1",
        "labelIds": ["INBOX" if mid == "m1" else "SENT"],
        "payload": {
            "headers": [
                {"name": name, "value": value} for name, value in fields.items()
            ]
        },
    }


@pytest.fixture
def gmail():
    g = Mock(spec=Gmail)
    g.sender_metadata.return_value = delivery()
    g.headers.return_value = metadata(
        Subject="Ticket count",
        References="<prior@example.com>",
        **{
            "Message-ID": "<original@example.com>",
            "Reply-To": "intruder@example.com",
            "Cc": "list@example.com",
        },
    )
    g.send_reply.return_value = {"id": "sent1", "threadId": "t1"}
    return g


def test_private_once(store, completed, gmail, harness):
    run, *_ = harness
    preview = run("gmail", "reply", str(completed))
    assert preview["to"] == ADDRESS and "131" in preview["body"]
    assert not outbox.lookup(store.db, completed)
    assert replies.deliver(store, gmail, BOX, completed) == {"status": "sent"}
    tid, raw = gmail.send_reply.call_args.args
    msg = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(raw))
    assert tid == "t1" and msg["To"] == ADDRESS and msg["From"] == BOX
    assert not msg["Cc"] and not msg["Bcc"] and not msg["Reply-To"]
    assert msg["In-Reply-To"] == "<original@example.com>"
    assert msg["References"] == "<prior@example.com> <original@example.com>"
    assert msg["Subject"] == "Ticket count"
    assert msg.get_content().strip().splitlines() == preview["body"].splitlines()
    assert not list(msg.iter_attachments())
    assert replies.deliver(store, gmail, BOX, completed)["status"] == "already_sent"
    gmail.send_reply.assert_called_once()


def test_uncertain_reconciles_without_resending(store, completed, gmail):
    def interrupt(*args):
        assert outbox.lookup(store.db, completed)["status"] == "uncertain"
        raise TimeoutError

    gmail.send_reply.side_effect = interrupt
    with pytest.raises(MailError, match="send_uncertain"):
        replies.deliver(store, gmail, BOX, completed)
    row = outbox.lookup(store.db, completed)
    gmail.sent_matches.return_value = []
    assert replies.deliver(store, gmail, BOX, completed)["status"] == "uncertain"
    gmail.sent_matches.return_value = [{"id": "sent1"}]
    gmail.headers.return_value = metadata(
        "sent1",
        To=ADDRESS,
        **{"Message-ID": row["reply_id"], "In-Reply-To": "<original@example.com>"},
    )
    gmail.headers.side_effect = [
        gmail.headers.return_value,
        metadata(**{"Message-ID": "<original@example.com>"}),
    ]
    assert (
        replies.deliver(store, gmail, BOX, completed, verify=True)["status"]
        == "verified"
    )
    assert outbox.lookup(store.db, completed)["provider_id"] == "sent1"
    gmail.send_reply.assert_called_once()


def test_rejected_retry_checks_sent_first(store, completed, gmail):
    gmail.send_reply.side_effect = [
        SendDeclined("gmail.send_declined"),
        {"id": "new", "threadId": "t1"},
    ]
    with pytest.raises(SendDeclined):
        replies.deliver(store, gmail, BOX, completed)
    assert outbox.lookup(store.db, completed)["status"] == "declined"
    gmail.sent_matches.return_value = []
    assert replies.deliver(store, gmail, BOX, completed)["status"] == "sent"
    gmail.sent_matches.assert_called_once()


@pytest.mark.parametrize(
    "mode", ["sender", "thread", "header", "revoked", "missing", "failed"]
)
def test_block_invalid_delivery(store, completed, gmail, mode):
    if mode == "sender":
        gmail.sender_metadata.return_value = delivery("other@gmail.com")
    if mode == "thread":
        gmail.headers.return_value["threadId"] = "other"
    if mode == "header":
        gmail.headers.return_value = metadata(
            Subject="hey\r\nBcc: intruder@example.com", **{"Message-ID": "<a@b>"}
        )
    if mode == "revoked":
        senders.change(store.db, BOX, ADDRESS, allow=False)
    if mode == "missing":
        gmail.headers.return_value = metadata(Subject="no id")
    if mode == "failed":
        with connect(store.db) as db:
            db.execute("UPDATE runs SET status='failed'")
    with pytest.raises(MailError):
        replies.deliver(store, gmail, BOX, completed)
    gmail.send_reply.assert_not_called()


def test_reservation_atomic(store, completed):
    req = outbox.request(store.db, BOX, completed)
    outbox.reserve(store.db, req, "<one@a>")
    with pytest.raises(MailError):
        outbox.reserve(store.db, req, "<two@a>")


def test_revoked_after_preview(store, completed):
    req = outbox.request(store.db, BOX, completed)
    senders.change(store.db, BOX, ADDRESS, allow=False)
    with pytest.raises(MailError):
        outbox.reserve(store.db, req, "<one@a>")


def test_verified_attachments_only(store, completed, gmail, monkeypatch):
    outputs = []
    for kind, data, tool in [
        ("png", b"chart", "chart"),
        ("xlsx", b"workbook", "export_excel"),
    ]:
        with store.publish(completed, kind, data, checked=True) as (_, record):
            outputs.append(
                dict(
                    type=kind,
                    artifact_id=str(record.artifact_id),
                    candidate=False,
                    tool=tool,
                )
            )
    result = dict(run_id=str(completed), status="completed", outputs=outputs)
    content = compose(store, completed, result, "irrelevant")
    assert len(content.attachments) == 2
    req = outbox.request(store.db, BOX, completed)
    encoded = replies.encode(
        BOX, req, {"message-id": "<source@test>"}, "<one@test>", content
    )
    msg = BytesParser(policy=policy.default).parsebytes(
        base64.urlsafe_b64decode(encoded)
    )
    assert [a.get_filename() for a in msg.iter_attachments()] == [
        "result-1.png",
        "result-2.xlsx",
    ]
    outputs[0]["candidate"] = True
    with pytest.raises(MailError):
        compose(store, completed, result, "ignored")
    outputs[0]["candidate"] = False
    (store.files / outputs[0]["artifact_id"]).write_bytes(b"changed")
    with pytest.raises(StorageError):
        compose(store, completed, result, "ignored")


def test_checked_facts_only(store, completed):
    rule = dict(kind="sum", column="count")
    check = dict(
        approved_id="table",
        check_id="check",
        rule=rule,
        verdict="pass",
        facts=dict(rows=9, included=9, value="131"),
    )
    output = dict(
        artifact_id="table", check_id="check", type="parquet", candidate=False
    )
    result = dict(
        run_id=str(completed),
        status="completed",
        outputs=[output],
        checks=[check],
        rule=rule,
    )
    assert "131" in compose(store, completed, result, "Sum").text
    check["verdict"] = "inconclusive"
    with pytest.raises(MailError):
        compose(store, completed, result, "Sum")
    check["verdict"] = "pass"
    check["approved_id"] = "other"
    with pytest.raises(MailError):
        compose(store, completed, result, "Sum")


def test_send_permission(client):
    vault, flow, _ = client
    creds = flow.return_value.run_local_server.return_value
    creds._granted_scopes = [auth.SEND, auth.READ]
    assert main(["gmail", "auth", "client.json", "--send"]) == 0
    vault.get_password.return_value = vault.set_password.call_args.args[-1]
    assert auth.load(BOX).has_scopes([auth.READ, auth.SEND])
    assert set(flow.call_args.kwargs["scopes"]) == {auth.READ, auth.SEND}


def test_send_api_refuses_redirect():
    api = fake()
    api.session.post.return_value.status_code = 302
    with pytest.raises(MailError, match="send_uncertain"):
        api.send_reply("thread", "raw")
    assert api.session.post.call_args.kwargs["allow_redirects"] is False
    assert api.session.post.call_args.kwargs["json"] == {
        "threadId": "thread",
        "raw": "raw",
    }
