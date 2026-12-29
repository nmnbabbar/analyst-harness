"""Resolve authenticated replies before the planner sees a request."""

import re
from dataclasses import dataclass
from sqlite3 import Connection

from analyst.contracts.files import Rejected
from analyst.services import followups
from analyst.storage.artifacts import ArtifactStore

# Only an explicit opening instruction can skip the version question.
NEW_FILES = re.compile(
    r"^(?:please )?use (?:the )?(?:new|attached|updated|replacement) "
    r"(?:files?|attachments?|spreadsheet|workbook|data|version)\b",
    re.I,
)


@dataclass(frozen=True)
class Turn:
    cid: str
    run: str
    state: str


def current(db: Connection, box: str, address: str, mid: str) -> Turn | None:
    rows = db.execute(
        """SELECT c.id,j.run_id,j.state FROM gmail_messages m
        JOIN conversations c ON c.mailbox=m.mailbox AND c.thread=m.thread_id
        JOIN jobs j ON j.conversation_id=c.id
        WHERE m.mailbox=? AND m.message_id=? AND c.owner=? AND j.revoked=0
        ORDER BY (j.state='waiting') DESC,j.rowid DESC LIMIT 2""",
        (box, mid, address),
    ).fetchall()
    if len(rows) == 2 and rows[1]["state"] == "waiting":
        raise Rejected("ambiguous_clarification")
    if rows:
        return Turn(*rows[0])
    return None


def inputs(store: ArtifactStore, turn: Turn | None, question: str, files: list):
    """Return the proposed set, optional previous set, and whether this is reuse."""
    if not turn:
        if not files:
            raise Rejected("missing_files")
        return files, [], False
    if turn.state != "completed":
        raise Rejected("thread_unavailable")
    if files and NEW_FILES.match(question) and "?" not in question:
        return files, [], False
    previous = followups.snapshots(store, turn.cid, turn.run)
    if not files or files == previous:
        return previous, [], True
    return files, previous, False
