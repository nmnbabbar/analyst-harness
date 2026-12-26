"""Stage eligible messages for analysis. No model calls or outbound email."""

import sqlite3
from pathlib import Path

from analyst.gmail.api import Gmail, inbox
from analyst.gmail.files import Rejected
from analyst.gmail.message import extract
from analyst.gmail.senders import sender
from analyst.storage.artifacts import ArtifactStore
from analyst.storage.db import connect


class Cancelled(Exception):
    """The message was claimed elsewhere or the sender lost approval."""


def _active(path: Path, box: str, mid: str) -> sqlite3.Row:
    with connect(path) as db:
        row = db.execute(
            """SELECT p.sender,m.thread_id FROM gmail_pending_requests p
               JOIN gmail_messages m USING(mailbox,message_id)
               JOIN gmail_approved_senders a ON a.mailbox=p.mailbox AND a.address=p.sender
               WHERE p.mailbox=? AND p.message_id=?""",
            (box, mid),
        ).fetchone()
        if not row:
            raise Cancelled
        return row


def _consume(db: sqlite3.Connection, box: str, mid: str) -> str:
    row = db.execute(
        "DELETE FROM gmail_pending_requests WHERE mailbox=? AND message_id=? RETURNING sender",
        (box, mid),
    ).fetchone()
    if not row:
        raise Cancelled
    return row[0]


def _read(store: ArtifactStore, box: str, mid: str, gmail: Gmail):
    row = _active(store.db, box, mid)
    meta = gmail.sender_metadata(mid)
    if not meta or sender(meta.get("payload", {}).get("headers", [])) != row["sender"]:
        raise Rejected("sender_changed")
    if meta.get("sizeEstimate", 0) > 2 * store.max_bytes + 256 * 1024:
        raise Rejected("size_limit")
    _active(store.db, box, mid)
    message = gmail.content(mid)
    if (
        message.get("id") != mid
        or message.get("threadId") != row["thread_id"]
        or not inbox(message)
    ):
        raise Rejected("message_changed")

    def fetch(aid: str) -> dict:
        _active(store.db, box, mid)
        return gmail.attachment(mid, aid)

    return extract(message.get("payload", {}), fetch, store.max_bytes)


def _stage(store: ArtifactStore, box: str, mid: str, gmail: Gmail) -> tuple[str, str]:
    try:
        question, inputs = _read(store, box, mid, gmail)
    except (Rejected, FileNotFoundError) as error:
        reason = str(error) if isinstance(error, Rejected) else "unavailable"
        with connect(store.db) as db:
            address = _consume(db, box, mid)
            db.execute(
                """INSERT INTO gmail_intake(mailbox,message_id,sender,status,reason)
                          VALUES(?,?,?,'rejected',?)""",
                (box, mid, address, reason),
            )
        return "rejected", reason
    with store.input_batch(inputs) as (db, run):
        address = _consume(db, box, mid)
        db.execute(
            """INSERT INTO gmail_intake(mailbox,message_id,sender,status,question,run_id)
                      VALUES(?,?,?,'ready',?,?)""",
            (box, mid, address, question, str(run.run_id)),
        )
    return "ready", str(run.run_id)


def ingest(store: ArtifactStore, box: str, gmail: Gmail) -> dict:
    with connect(store.db) as db:
        ids = db.execute(
            "SELECT message_id FROM gmail_pending_requests WHERE mailbox=? ORDER BY rowid LIMIT 20",
            (box,),
        ).fetchall()
    result = {"ready": [], "rejected": []}
    for row in ids:
        try:
            status, value = _stage(store, box, row[0], gmail)
            result[status].append(value)
        except Cancelled:
            continue
    return result
