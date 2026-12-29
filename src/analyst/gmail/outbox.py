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
    kind: str


def reply_kind(state: str, version: int | None) -> str:
    if state == "completed":
        return "result"
    if state == "waiting":
        return "version_question" if version is None else "clarification"
    raise MailError("gmail.reply_ineligible")


def request(path: Path, box: str, run: UUID) -> Request:
    with connect(path) as db:
        row = db.execute(
            """SELECT coalesce((SELECT source_message_id FROM messages WHERE run_id=j.run_id
                      AND source_message_id IS NOT NULL ORDER BY id DESC LIMIT 1),g.message_id),
                      m.thread_id,g.sender,g.question,a.approved_ms,j.state,j.input_version
               FROM gmail_intake g JOIN gmail_messages m USING(mailbox,message_id)
               JOIN gmail_approved_senders a ON a.mailbox=g.mailbox AND a.address=g.sender
               JOIN runs r ON r.run_id=g.run_id JOIN jobs j ON j.run_id=g.run_id
               WHERE g.mailbox=? AND g.run_id=? AND g.status='ready' AND j.revoked=0
               AND ((g.analysis_status='completed' AND r.status='completed' AND j.state='completed')
                    OR (j.state='waiting' AND r.status='pending'))""",
            (box, str(run)),
        ).fetchone()
        if not row:
            raise MailError("gmail.reply_ineligible")
        mid, thread, address, question, approved, state, version = row
        kind = reply_kind(state, version)
        if state == "waiting":
            prompt = db.execute(
                "SELECT content FROM messages WHERE run_id=? AND role=?",
                (str(run), kind),
            ).fetchone()
            if not prompt:
                raise MailError("gmail.reply_ineligible")
            question = prompt[0]
        return Request(run, box, mid, thread, address, question, approved, kind)


def lookup(path: Path, run: UUID, kind: str = "result"):
    with connect(path) as db:
        return db.execute(
            "SELECT * FROM gmail_replies WHERE run_id=? AND kind=?", (str(run), kind)
        ).fetchone()


def reserve(path: Path, req: Request, reply_id: str) -> None:
    with connect(path) as db:
        # Approval and the current turn must still match under the same write lock.
        row = db.execute(
            """INSERT INTO gmail_replies(run_id,mailbox,message_id,reply_id,status,kind,verify_after)
            SELECT g.run_id,g.mailbox,?,?,'uncertain',?,unixepoch()+60
            FROM gmail_intake g JOIN jobs j USING(run_id)
            JOIN gmail_approved_senders a ON a.mailbox=g.mailbox AND a.address=g.sender
            WHERE g.run_id=? AND g.mailbox=? AND g.sender=? AND a.approved_ms=?
            AND g.status='ready' AND j.revoked=0 AND
            CASE WHEN j.state='completed' THEN 'result'
                 WHEN j.state='waiting' AND j.input_version IS NULL THEN 'version_question'
                 WHEN j.state='waiting' THEN 'clarification' END=?
            ON CONFLICT(run_id,kind) DO UPDATE SET status='uncertain',verify_after=excluded.verify_after
            WHERE gmail_replies.status='declined' AND gmail_replies.reply_id=excluded.reply_id""",
            (
                req.mid,
                reply_id,
                req.kind,
                str(req.run),
                req.box,
                req.recipient,
                req.approved_ms,
                req.kind,
            ),
        )
        if row.rowcount != 1:
            raise MailError("gmail.reply_not_reserved")


def record(
    path: Path, run: UUID, provider_id: str | None, kind: str = "result"
) -> None:
    with connect(path) as db:
        db.execute(
            """UPDATE gmail_replies SET status=?,provider_id=?,
                      sent_at=CASE WHEN ? IS NOT NULL THEN CURRENT_TIMESTAMP END
                      WHERE run_id=? AND kind=? AND status IN ('uncertain','declined')""",
            (
                "sent" if provider_id else "declined",
                provider_id,
                provider_id,
                str(run),
                kind,
            ),
        )


def pending(path: Path, box: str):
    """Claim a due Sent check, including a question already answered by email."""
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """SELECT o.run_id,o.message_id,m.thread_id,g.sender,a.approved_ms,o.kind,o.reply_id
            FROM gmail_replies o JOIN jobs j USING(run_id) JOIN gmail_intake g USING(run_id)
            JOIN gmail_messages m ON m.mailbox=o.mailbox AND m.message_id=o.message_id
            JOIN gmail_approved_senders a ON a.mailbox=o.mailbox AND a.address=g.sender
            WHERE o.mailbox=? AND o.status='uncertain' AND o.verify_after<=unixepoch()
              AND g.status='ready' AND j.revoked=0
            ORDER BY o.verify_after,o.rowid LIMIT 1""",
            (box,),
        ).fetchone()
        if not row:
            return None
        run, mid, thread, sender, approved, kind, reply_id = row
        db.execute(
            """UPDATE gmail_replies SET verify_after=unixepoch()+900
                WHERE run_id=? AND kind=?""",
            (run, kind),
        )
        return Request(
            UUID(run), box, mid, thread, sender, "", approved, kind
        ), reply_id
