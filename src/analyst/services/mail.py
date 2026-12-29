"""Keep Gmail sessions and consent outside the request and analysis services."""

import logging
from contextlib import contextmanager
from time import monotonic
from uuid import UUID

from google.auth.transport.requests import AuthorizedSession

from analyst.config import Settings
from analyst.gmail import auth, outbox
from analyst.gmail.api import Gmail
from analyst.gmail.auth import MailError, mailbox_key
from analyst.gmail.intake import ingest
from analyst.gmail.replies import content_for, deliver, reconcile
from analyst.gmail.sync import sync
from analyst.logging_config import elapsed, trace
from analyst.services.requests import event
from analyst.storage.artifacts import ArtifactStore
from analyst.storage.db import connect


def authorize(settings: Settings, access: str):
    if not settings.gmail_client_file:
        raise MailError("gmail.desktop_client_required")
    address = settings.gmail_mailbox
    box = mailbox_key(address)
    credentials = auth.authorize(
        settings.gmail_client_file,
        address,
        read=access == "read",
        send=access == "send",
    )
    with AuthorizedSession(credentials) as session:
        Gmail(session).profile(box)
    auth.save(box, credentials)
    return {"authorized": True, "access": access}


@contextmanager
def session(settings: Settings, *, read=True, send=False):
    box = mailbox_key(settings.gmail_mailbox)
    credentials = auth.load(box)
    if read and not credentials.has_scopes([auth.READ]):
        raise MailError("gmail.read_consent_required")
    if send and (not settings.gmail_sending or not credentials.has_scopes([auth.SEND])):
        raise MailError("gmail.send_disabled")
    with AuthorizedSession(
        credentials, max_refresh_attempts=0 if send else 2
    ) as client:
        yield box, Gmail(client)


def poll(
    store: ArtifactStore,
    settings: Settings,
    mode: str = "queue",
    *,
    auto_reply: bool = False,
):
    start = monotonic()
    trace("gmail.poll_started", level=logging.DEBUG, kind=mode)
    with session(settings, read=mode != "sync", send=auto_reply) as (box, gmail):
        summary = sync(store.db, box, gmail)
        if mode != "sync":
            summary.update(
                ingest(store, box, gmail, queue=mode == "queue", deliver=auto_reply)
            )
        counts = {
            key: len(summary.get(key, [])) for key in ("ready", "waiting", "rejected")
        }
        trace(
            "gmail.poll_finished",
            level=logging.INFO if any(counts.values()) else logging.DEBUG,
            duration_ms=elapsed(start),
            kind=mode,
            **counts,
        )
        return summary


def preview(store: ArtifactStore, settings: Settings, run: UUID):
    req = outbox.request(store.db, mailbox_key(settings.gmail_mailbox), run)
    content = content_for(store, req)
    row = outbox.lookup(store.db, run, req.kind)
    return {
        "status": row["status"] if row else "unsent",
        "kind": req.kind,
        "to": req.recipient,
        "body": content.text,
        "attachments": [name for name, _ in content.attachments],
    }


def reply(
    store: ArtifactStore,
    settings: Settings,
    run: UUID,
    *,
    verify: bool = False,
    expected_kind: str | None = None,
):
    if not verify and not settings.gmail_sending:
        raise MailError("gmail.send_disabled")
    start = monotonic()
    trace("gmail.verifying" if verify else "gmail.delivering", run_id=run)
    with session(settings, send=not verify) as (_, gmail):
        result = deliver(
            store,
            gmail,
            settings.gmail_mailbox,
            run,
            verify=verify,
            expected_kind=expected_kind,
        )
    trace(
        "gmail.reply_processed",
        run_id=run,
        kind=result["status"],
        duration_ms=elapsed(start),
    )
    return result


def connection(settings: Settings):
    with session(settings, read=False) as (box, gmail):
        gmail.profile(box)
        return {
            "connected": True,
            "read": gmail.session.credentials.has_scopes([auth.READ]),
            "send_consent": gmail.session.credentials.has_scopes([auth.SEND]),
            "sending_enabled": settings.gmail_sending,
            "polling": settings.gmail_polling,
        }


def reconcile_one(store: ArtifactStore, settings: Settings) -> bool:
    due = outbox.pending(store.db, mailbox_key(settings.gmail_mailbox))
    if not due:
        return False
    req, marker = due
    with session(settings) as (_, gmail):
        verified = reconcile(store, gmail, req, marker)
    with connect(store.db) as db:
        event(
            db, str(req.run), "delivery.verified" if verified else "delivery.uncertain"
        )
    return True
