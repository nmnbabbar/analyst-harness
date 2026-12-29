"""Stage eligible messages for analysis. No model calls or outbound email."""

import sqlite3
from pathlib import Path

from analyst.contracts.files import Rejected
from analyst.gmail import threads
from analyst.gmail.api import Gmail, inbox
from analyst.gmail.message import extract
from analyst.gmail.senders import sender
from analyst.graph.local import parse
from analyst.services.requests import (
    Conflict,
    Missing,
    mail_conversation,
    register,
    respond,
)
from analyst.storage.artifacts import ArtifactStore, StorageError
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

    return extract(message.get("payload", {}), fetch, store.max_bytes, allow_reply=True)


def _stage(
    store: ArtifactStore,
    box: str,
    mid: str,
    gmail: Gmail,
    *,
    queue: bool,
    deliver: bool,
) -> tuple[str, str]:
    question, files = _read(store, box, mid, gmail)
    address = _active(store.db, box, mid)["sender"]
    with connect(store.db) as db:
        db.execute("BEGIN IMMEDIATE")
        turn = threads.current(db, box, address, mid)
        if turn and turn.state == "waiting":
            if files:
                raise Rejected("answer_without_attachments")
            _consume(db, box, mid)
            try:
                respond(
                    db,
                    turn.cid,
                    turn.run,
                    question,
                    mid=mid,
                    stage=not queue,
                    deliver=deliver and queue,
                )
            except StorageError:
                raise Rejected("invalid_version_choice") from None
            return "ready", turn.run

    inputs, alternative, reuse = threads.inputs(store, turn, question, files)
    with store.input_batch(inputs, alternative=alternative) as (db, run):
        address = _consume(db, box, mid)
        if threads.current(db, box, address, mid) != turn:
            raise Cancelled  # Roll back the claim. Re-read the thread on the next poll.
        db.execute(
            """INSERT INTO gmail_intake(mailbox,message_id,sender,status,question,run_id)
                      VALUES(?,?,?,'ready',?,?)""",
            (box, mid, address, question, str(run.run_id)),
        )
        cid = mail_conversation(db, box, address, mid)
        register(
            db,
            str(run.run_id),
            cid,
            question,
            staged=not queue,
            local_only=not turn and len(files) == 1 and parse(question) is not None,
            deliver=deliver and queue,
            prior=turn.run if turn else None,
            reuse=reuse,
            alternative_count=len(alternative),
        )
    return ("waiting" if alternative else "ready"), str(run.run_id)


def _process(store, box, mid, gmail, *, queue, deliver):
    try:
        return _stage(store, box, mid, gmail, queue=queue, deliver=deliver)
    except (Rejected, FileNotFoundError, StorageError, Conflict, Missing) as error:
        reason = str(error) if isinstance(error, Rejected) else "unavailable"
        with connect(store.db) as db:
            address = _consume(db, box, mid)
            db.execute(
                """INSERT INTO gmail_intake(mailbox,message_id,sender,status,reason)
                          VALUES(?,?,?,'rejected',?)""",
                (box, mid, address, reason),
            )
        return "rejected", reason


def ingest(
    store: ArtifactStore,
    box: str,
    gmail: Gmail,
    *,
    queue: bool = False,
    deliver: bool = False,
) -> dict:
    with connect(store.db) as db:
        ids = db.execute(
            "SELECT message_id FROM gmail_pending_requests WHERE mailbox=? ORDER BY rowid LIMIT 20",
            (box,),
        ).fetchall()
    result = {"ready": [], "rejected": []}
    for row in ids:
        try:
            status, value = _process(
                store, box, row[0], gmail, queue=queue, deliver=deliver
            )
            result.setdefault(status, []).append(value)
        except Cancelled:
            continue
    return result
