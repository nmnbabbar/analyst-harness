"""Run ownership across concurrent CLI processes."""

from pathlib import Path

from analyst.storage.artifacts import StorageError
from analyst.storage.db import connect


def claim_run(path: Path, thread: str, *, resume: bool = False) -> None:
    # Only one process can claim a new or paused run.
    with connect(path) as db:
        claim = db.execute(
            "UPDATE runs SET status='running' WHERE run_id=? AND status='pending'",
            (thread,),
        )
        if claim.rowcount != 1:
            raise StorageError("Run is busy or finished")
        # The write lock covers both the sender check and the transition.
        if db.execute(
            "SELECT 1 FROM gmail_intake WHERE run_id=?", (thread,)
        ).fetchone():
            authorized = db.execute(
                """UPDATE gmail_intake SET analysis_status='running'
                   WHERE run_id=? AND status='ready' AND analysis_status IS ?
                   AND EXISTS (SELECT 1 FROM gmail_approved_senders a
                               WHERE a.mailbox=gmail_intake.mailbox
                               AND a.address=gmail_intake.sender)""",
                (thread, "waiting" if resume else None),
            )
            if authorized.rowcount != 1:
                raise StorageError("Email request is no longer eligible")


def is_email_run(path: Path, thread: str) -> bool:
    with connect(path) as db:
        return (
            db.execute(
                "SELECT 1 FROM gmail_intake WHERE run_id=?", (thread,)
            ).fetchone()
            is not None
        )


def finish_run(path: Path, thread: str, status: str) -> bool:
    """Record completion and tell the caller if approval was revoked mid-run."""
    with connect(path) as db:
        mail = db.execute(
            """UPDATE gmail_intake SET analysis_status=
               CASE WHEN status='cancelled' THEN 'failed' ELSE ? END WHERE run_id=?
               RETURNING status""",
            ("waiting" if status == "pending" else status, thread),
        ).fetchone()
        cancelled = mail is not None and mail["status"] == "cancelled"
        db.execute(
            "UPDATE runs SET status=? WHERE run_id=?",
            ("failed" if cancelled else status, thread),
        )
    return cancelled
