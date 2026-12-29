import asyncio
import json
from unittest.mock import Mock

import pytest
from google.oauth2.credentials import Credentials

from analyst.config import Settings
from analyst.gmail import auth, senders
from analyst.gmail.api import BASE, Gmail, TemporaryFailure
from analyst.gmail.auth import SCOPE, MailError
from analyst.gmail.main import command, main, parser
from analyst.gmail.sync import sync
from analyst.services import mail
from analyst.storage.db import connect, migrate
from analyst.workers.runtime import Runtime

BOX = "testbox@gmail.com"
PROFILE = {"emailAddress": "Test.Box@gmail.com", "historyId": "41"}
MESSAGE = {"id": "m1", "threadId": "t1", "labelIds": ["INBOX"]}


def history(*items):
    return {
        "historyId": "52",
        "history": [{"messagesAdded": [{"message": item} for item in items]}],
    }


def fake(*pages):
    session = Mock()
    session.get.side_effect = [
        Mock(
            status_code=page if isinstance(page, int) else 200,
            json=Mock(return_value=page),
        )
        for page in pages
    ]
    return Gmail(session)


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "app.sqlite"
    migrate(path)
    return path


def state(db):
    with connect(db) as con:
        cursor = con.execute("SELECT history_id FROM gmail_sync").fetchone()
        rows = con.execute("SELECT message_id FROM gmail_messages ORDER BY 1")
        return cursor[0] if cursor else None, [row[0] for row in rows]


def baseline(db):
    api = fake(PROFILE)
    assert sync(db, BOX, api) == {
        "mode": "baseline",
        "new_messages": 0,
        "approved_requests": 0,
    }
    api.session.get.assert_called_once_with(
        BASE + "profile",
        params={"fields": "emailAddress,historyId"},
        timeout=20,
        allow_redirects=False,
    )
    assert state(db) == ("41", [])


def test_new_only_restart_and_replay(db):
    baseline(db)
    filtered = [
        dict(MESSAGE, id="bad", labelIds=labels)
        for labels in (["SENT", "INBOX"], ["TRASH"], ["DRAFT"], ["SPAM"], [])
    ]
    page = dict(history(MESSAGE, *filtered), nextPageToken="second")
    api = fake(PROFILE, page, history(MESSAGE, {"id": "m2"}), dict(MESSAGE, id="m2"))
    assert sync(db, BOX, api)["new_messages"] == 2
    calls = api.session.get.call_args_list
    assert calls[2].kwargs["params"]["pageToken"] == "second"
    assert calls[2].kwargs["params"]["startHistoryId"] == "41"
    assert calls[3].kwargs["params"]["format"] == "metadata"
    assert state(db) == ("52", ["m1", "m2"])
    migrate(db)
    replay = fake(PROFILE, history(MESSAGE))
    assert sync(db, BOX, replay)["new_messages"] == 0
    assert (
        replay.session.get.call_args_list[1].kwargs["params"]["startHistoryId"] == "52"
    )


def test_incomplete_page_does_not_advance(db):
    baseline(db)
    with pytest.raises(TemporaryFailure):
        sync(
            db, BOX, fake(PROFILE, dict(history(MESSAGE), nextPageToken="second"), 503)
        )
    assert state(db) == ("41", [])
    assert sync(db, BOX, fake(PROFILE, history(MESSAGE)))["new_messages"] == 1


def test_recovery_respects_baseline(db):
    baseline(db)
    with connect(db) as con:
        start = con.execute("SELECT started_ms FROM gmail_sync").fetchone()[0]
    api = fake(
        dict(PROFILE, historyId="88"),
        404,
        {"messages": [{"id": "old"}, {"id": "m1"}, {"id": "gone"}]},
        dict(MESSAGE, id="old", internalDate=str(start - 1000)),
        dict(MESSAGE, internalDate=str(start + 1000)),
        404,
    )
    assert sync(db, BOX, api) == {
        "mode": "recovery",
        "new_messages": 1,
        "approved_requests": 0,
    }
    assert state(db) == ("88", ["m1"])


def test_wrong_account(db):
    with pytest.raises(MailError, match="wrong_account"):
        sync(db, "other@gmail.com", fake(PROFILE))
    assert state(db) == (None, [])
    assert auth.mailbox_key("te.st@company.example") != "test@company.example"


def test_watch_retries_then_recovers(work, monkeypatch):
    runtime = Runtime(work.settings, work.store)
    api = fake(429, 503, PROFILE)
    delays = []

    async def timeout(awaitable, delay):
        awaitable.close()
        delays.append(delay)
        if len(delays) == 3:
            runtime.stop.set()
        raise TimeoutError

    monkeypatch.setattr(asyncio, "wait_for", timeout)
    asyncio.run(runtime.loop("gmail", lambda: sync(work.store.db, BOX, api), 60))
    assert delays == [120, 240, 60]
    assert state(work.store.db) == ("41", [])


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ANALYST_GMAIL_MAILBOX", BOX)
    monkeypatch.setenv("ANALYST_DATA_DIR", "state")
    path = tmp_path / "client.json"
    monkeypatch.setenv("ANALYST_GMAIL_CLIENT_FILE", str(path))
    path.write_text(
        json.dumps(
            {
                "installed": {
                    "client_id": "test",
                    "client_secret": "secret",
                    "token_uri": "https://unsafe.invalid",
                }
            }
        )
    )
    vault = Mock()
    monkeypatch.setattr(auth, "vault", lambda: vault)
    flow = Mock()
    monkeypatch.setattr(auth.InstalledAppFlow, "from_client_config", flow)
    flow.return_value.run_local_server.return_value = Credentials(
        "access",
        refresh_token="refresh",
        client_id="test",
        client_secret="secret",
        granted_scopes=[SCOPE],
    )
    session = Mock()
    monkeypatch.setattr(mail, "AuthorizedSession", session)
    session.return_value.__enter__ = Mock(return_value=fake(PROFILE).session)
    session.return_value.__exit__ = Mock(return_value=False)
    return vault, flow, session


def test_desktop_consent_and_storage(client, capsys):
    vault, flow, _ = client
    assert mail.authorize(Settings(), "metadata") == {
        "authorized": True,
        "access": "metadata",
    }
    assert flow.call_args.args[0]["installed"]["token_uri"] == auth.TOKEN_URL
    assert flow.call_args.kwargs["scopes"] == [SCOPE]
    assert flow.call_args.kwargs["autogenerate_code_verifier"]
    callback = flow.return_value.run_local_server.call_args.kwargs
    assert callback["host"] == "127.0.0.1" and callback["port"] == 0
    saved = vault.set_password.call_args.args[-1]
    assert "access" not in saved
    vault.get_password.return_value = saved
    assert auth.load(BOX).refresh_token == "refresh"
    output = capsys.readouterr()
    assert not output.out
    assert not output.err


def test_reject_other_account_before_saving(client, capsys, monkeypatch):
    vault, _, _ = client
    monkeypatch.setenv("ANALYST_GMAIL_MAILBOX", "other@gmail.com")
    with pytest.raises(MailError, match="wrong_account"):
        mail.authorize(Settings(), "metadata")
    vault.set_password.assert_not_called()


def test_reject_excess_scope(client):
    vault, flow, _ = client
    flow.return_value.run_local_server.return_value = Credentials(
        "access", refresh_token="refresh", granted_scopes=[SCOPE, "send"]
    )
    with pytest.raises(MailError, match="scope_mismatch"):
        mail.authorize(Settings(), "metadata")
    vault.set_password.assert_not_called()


def test_safe_error_and_missing_credentials(client, capsys):
    vault, flow, _ = client
    flow.return_value.run_local_server.side_effect = ValueError("sensitive callback")
    assert main(["connect", "metadata"]) == 1
    assert "sensitive" not in capsys.readouterr().err
    vault.get_password.return_value = None
    assert main(["poll", "sync"]) == 1
    assert "gmail.auth_required" in capsys.readouterr().err


ADDRESS = "tester@gmail.com"


def delivery(address=ADDRESS, **updates):
    fields = {
        "From": f"Personal Tester <{address}>",
        "Return-Path": f"<{address}>",
        "Authentication-Results": (
            "mx.google.com; dkim=pass header.i=@gmail.com;\r\n "
            f"spf=pass (google.com: permitted) smtp.mailfrom={address}; "
            "dmarc=pass (p=NONE sp=QUARANTINE dis=NONE) header.from=gmail.com"
        ),
        **updates,
    }
    return dict(
        MESSAGE,
        internalDate="4102444800000",
        payload={
            "headers": [
                {"name": name, "value": value} for name, value in fields.items()
            ]
        },
    )


def pending(db):
    with connect(db) as con:
        return [
            tuple(row)
            for row in con.execute(
                "SELECT message_id,sender FROM gmail_pending_requests"
            )
        ]


def test_sender_admin(work):
    def cli(*args):
        return command(parser().parse_args(args), work.settings, work.store)

    assert cli("senders") == []
    assert cli("approve", ADDRESS.upper()) == {"changed": True}
    assert cli("approve", ADDRESS) == {"changed": False}
    assert cli("senders") == [ADDRESS]
    assert cli("revoke", ADDRESS) == {"changed": True}
    assert cli("senders") == []


@pytest.mark.parametrize(
    "address",
    [
        "*@gmail.com",
        "a@b",
        "a@gmail.com,b@gmail.com",
        "Name <a@gmail.com>",
        "test.box@gmail.com",
    ],
)
def test_invalid_approval(db, address):
    with pytest.raises(MailError):
        senders.change(db, BOX, address, allow=True)


@pytest.mark.parametrize(
    "item",
    [
        delivery("stranger@gmail.com"),
        delivery("tester+tag@gmail.com"),
        delivery("tes.ter@gmail.com"),
        delivery(From="tester@gmail.com, other@gmail.com"),
        delivery(From="tester@gmail.com <other@gmail.com>"),
        delivery(**{"Return-Path": "<other@gmail.com>"}),
        delivery(**{"Auto-Submitted": "auto-replied"}),
        delivery(**{"List-Id": "automated"}),
        dict(delivery(), internalDate="10"),
        dict(delivery(), labelIds=["TRASH"]),
        dict(delivery(), id="other"),
        404,
    ],
)
def test_ineligible_message_never_queued(db, item):
    baseline(db)
    senders.change(db, BOX, ADDRESS, allow=True)
    result = sync(db, BOX, fake(PROFILE, history(MESSAGE), item))
    assert result["new_messages"] == 1
    assert result["approved_requests"] == 0
    assert not pending(db)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("mx.google.com", "untrusted.example"),
        ("spf=pass", "spf=fail"),
        ("dmarc=pass", "dmarc=fail"),
        ("smtp.mailfrom=tester", "smtp.mailfrom=other"),
        ("header.from=gmail.com", "header.from=other.example"),
        ("spf=pass", "spf=fail; spf=pass"),
    ],
)
def test_failed_authentication(key, value):
    headers = delivery()["payload"]["headers"]
    headers[-1]["value"] = headers[-1]["value"].replace(key, value)
    assert senders.sender(headers) is None


def test_duplicate_or_missing_identity_headers():
    headers = delivery()["payload"]["headers"]
    for header in headers:
        assert senders.sender([*headers, header]) is None
        assert senders.sender([item for item in headers if item != header]) is None


def test_allow_once_then_revoke(db):
    baseline(db)
    senders.change(db, BOX, ADDRESS, allow=True)
    assert not senders.approved(db, "other@gmail.com")
    api = fake(PROFILE, history(MESSAGE, MESSAGE), delivery())
    assert sync(db, BOX, api)["approved_requests"] == 1
    params = api.session.get.call_args.kwargs["params"]
    assert params["format"] == "metadata" and "Subject" not in params["metadataHeaders"]
    assert pending(db) == [("m1", ADDRESS)]
    senders.change(db, BOX, ADDRESS, allow=False)
    assert not pending(db)
    senders.change(db, BOX, ADDRESS, allow=True)
    assert sync(db, BOX, fake(PROFILE, history(MESSAGE)))["approved_requests"] == 0
    assert not pending(db)


def test_revocation_while_fetching(db, monkeypatch):
    baseline(db)
    senders.change(db, BOX, ADDRESS, allow=True)
    api = fake(PROFILE, history(MESSAGE))

    def fetch(mid):
        senders.change(db, BOX, ADDRESS, allow=False)
        return delivery()

    monkeypatch.setattr(api, "sender_metadata", fetch)
    assert sync(db, BOX, api)["approved_requests"] == 0
    assert not pending(db)


def test_metadata_failure_retries_same_cursor(db):
    baseline(db)
    senders.change(db, BOX, ADDRESS, allow=True)
    with pytest.raises(TemporaryFailure):
        sync(db, BOX, fake(PROFILE, history(MESSAGE), 503))
    assert state(db) == ("41", [])
    assert not pending(db)
    assert (
        sync(db, BOX, fake(PROFILE, history(MESSAGE), delivery()))["approved_requests"]
        == 1
    )


def test_legacy_credentials_disallow_ingest(client, capsys):
    vault, _, session = client
    vault.get_password.return_value = json.dumps(
        dict(client_id="test", client_secret="secret", refresh_token="refresh")
    )
    with (
        pytest.raises(MailError, match="read_consent_required"),
        mail.session(Settings()),
    ):
        pytest.fail("Unexpected session")
    session.assert_not_called()


def test_read_only_upgrade(client):
    vault, flow, _ = client
    flow.return_value.run_local_server.return_value = Credentials(
        "access",
        refresh_token="refresh",
        client_id="test",
        client_secret="secret",
        granted_scopes=[auth.READ],
    )
    assert mail.authorize(Settings(), "read")["authorized"]
    assert flow.call_args.kwargs["scopes"] == [auth.READ]
    vault.get_password.return_value = vault.set_password.call_args.args[-1]
    assert auth.load(BOX).has_scopes([auth.READ])
