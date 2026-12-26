"""Save all pages and the next history position in the same transaction."""

import sqlite3
import time
from pathlib import Path

from analyst.gmail.api import Gmail
from analyst.gmail.auth import MailError
from analyst.gmail.senders import approved, sender
from analyst.storage.db import connect


def _screen(
    path: Path, mailbox: str, gmail: Gmail, messages: dict[str, str]
) -> dict[str, tuple[str, int]]:
    allowed = set(approved(path, mailbox))
    if not allowed or not messages:
        return {}
    with connect(path) as db:
        unseen = [
            mid
            for mid in messages
            if not db.execute(
                "SELECT 1 FROM gmail_messages WHERE mailbox=? AND message_id=?",
                (mailbox, mid),
            ).fetchone()
        ]
    candidates = {}
    for mid in unseen:
        item = gmail.sender_metadata(mid)
        if item:
            address = sender(item.get("payload", {}).get("headers", []))
            if address and address in allowed:
                candidates[mid] = (address, int(item["internalDate"]))
    return candidates


def _record(
    db: sqlite3.Connection,
    mailbox: str,
    messages: dict[str, str],
    candidates: dict[str, tuple[str, int]],
) -> tuple[int, int]:
    discovered = queued = 0
    for mid, tid in messages.items():
        inserted = db.execute(
            """INSERT INTO gmail_messages(mailbox,message_id,thread_id) VALUES(?,?,?)
               ON CONFLICT(mailbox,message_id) DO NOTHING""",
            (mailbox, mid, tid),
        ).rowcount
        discovered += inserted
        if inserted and mid in candidates:
            address, received = candidates[mid]
            # Recheck permission under the same write lock as the history update.
            queued += db.execute(
                """INSERT INTO gmail_pending_requests(mailbox,message_id,sender)
                   SELECT mailbox,?,address FROM gmail_approved_senders
                   WHERE mailbox=? AND address=? AND approved_ms<=?""",
                (mid, mailbox, address, received),
            ).rowcount
    return discovered, queued


def sync(path: Path, mailbox: str, gmail: Gmail) -> dict:
    with connect(path) as db:
        previous = db.execute(
            "SELECT history_id,started_ms FROM gmail_sync WHERE mailbox=?", (mailbox,)
        ).fetchone()

    # Capture the recovery watermark before listing so concurrent arrivals
    # are replayed on the next poll, where the primary key deduplicates them.
    started = time.time_ns() // 1_000_000
    cursor = gmail.profile(mailbox)
    mode = "baseline"
    messages = {}
    if previous:
        mode = "incremental"
        try:
            cursor, messages = gmail.changes(previous["history_id"])
        except FileNotFoundError:
            mode = "recovery"
            messages = gmail.recover(previous["started_ms"])

    candidates = _screen(path, mailbox, gmail, messages)
    with connect(path) as db:
        if previous:
            changed = db.execute(
                "UPDATE gmail_sync SET history_id=? WHERE mailbox=? AND history_id=?",
                (cursor, mailbox, previous["history_id"]),
            )
            if not changed.rowcount:
                raise MailError("gmail.concurrent_sync")
        else:
            db.execute(
                "INSERT INTO gmail_sync VALUES(?,?,?)", (mailbox, cursor, started)
            )
        inserted, queued = _record(db, mailbox, messages, candidates)
    return {"mode": mode, "new_messages": inserted, "approved_requests": queued}
