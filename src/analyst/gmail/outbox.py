"""Durable one-reply reservation and mailbox-specific authorization."""

from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from analyst.gmail.auth import MailError
from analyst.storage.db import connect


@dataclass(frozen=True)
class Request:
    run: UUID
    box: str
    mid: str
    thread: str
    recipient: str
    question: str
    approved_ms: int


def request(path: Path, box: str, run: UUID) -> Request:
    with connect(path) as db:
        row = db.execute(
            """SELECT g.message_id,m.thread_id,g.sender,g.question,a.approved_ms
               FROM gmail_intake g JOIN gmail_messages m USING(mailbox,message_id)
               JOIN gmail_approved_senders a ON a.mailbox=g.mailbox AND a.address=g.sender
               JOIN runs r ON r.run_id=g.run_id
               WHERE g.mailbox=? AND g.run_id=? AND g.status='ready'
               AND g.analysis_status='completed' AND r.status='completed'""",
            (box, str(run)),
        ).fetchone()
    if not row:
        raise MailError("gmail.reply_ineligible")
    return Request(run, box, *row)


def lookup(path: Path, run: UUID):
    with connect(path) as db:
        return db.execute(
            "SELECT * FROM gmail_replies WHERE run_id=?", (str(run),)
        ).fetchone()


def reserve(path: Path, req: Request, reply_id: str) -> None:
    with connect(path) as db:
        # Recheck the exact approval generation under the write lock.
        row = db.execute(
            """INSERT INTO gmail_replies(run_id,mailbox,message_id,reply_id,status)
            SELECT g.run_id,g.mailbox,g.message_id,?,'uncertain'
            FROM gmail_intake g JOIN gmail_approved_senders a
            ON a.mailbox=g.mailbox AND a.address=g.sender
            WHERE g.run_id=? AND g.mailbox=? AND g.message_id=? AND g.sender=?
            AND a.approved_ms=? AND g.status='ready' AND g.analysis_status='completed'
            ON CONFLICT(run_id) DO UPDATE SET status='uncertain'
            WHERE gmail_replies.status='declined' AND gmail_replies.reply_id=excluded.reply_id""",
            (reply_id, str(req.run), req.box, req.mid, req.recipient, req.approved_ms),
        )
        if row.rowcount != 1:
            raise MailError("gmail.reply_not_reserved")


def record(path: Path, run: UUID, provider_id: str | None) -> None:
    with connect(path) as db:
        db.execute(
            """UPDATE gmail_replies SET status=?,provider_id=?,
                      sent_at=CASE WHEN ? IS NOT NULL THEN CURRENT_TIMESTAMP END
                      WHERE run_id=? AND status!='sent'""",
            ("sent" if provider_id else "declined", provider_id, provider_id, str(run)),
        )
