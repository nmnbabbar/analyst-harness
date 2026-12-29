"""Create a run, its input snapshots and its queue entry as a single unit."""

import hashlib
import logging
from pathlib import Path
from sqlite3 import Connection
from time import time_ns
from uuid import UUID, uuid4

from analyst.checks.policy import Rule
from analyst.contracts.files import file_type, validate
from analyst.graph.local import parse
from analyst.graph.state import MAX_FILES
from analyst.logging_config import trace
from analyst.services import followups
from analyst.services.followups import Conflict, Missing
from analyst.storage.artifacts import ArtifactStore, StorageError
from analyst.storage.db import connect


def event(
    db: Connection,
    run: str,
    name: str,
    *,
    duration_ms=None,
    tool=None,
    rule=None,
    reason=None,
    retry=False,
    attempt_id=None,
    revision=None,
    step_index=None,
):
    db.execute(
        """INSERT INTO events(run_id,event,recorded_ms,duration_ms,tool,rule,reason,retry,
                              attempt_id,revision,step_index)
           VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (
            run,
            name,
            time_ns() // 1_000_000,
            duration_ms,
            tool,
            rule,
            reason,
            retry,
            attempt_id,
            revision,
            step_index,
        ),
    )
    if name.startswith(("delivery.", "recovery.")) or name == "analysis.interrupted":
        warning = name.endswith(("uncertain", "needs_review", "interrupted", "failed"))
        trace(name, run_id=run, level=logging.WARNING if warning else logging.INFO)


def create(path: Path, owner: str) -> str:
    key = str(uuid4())
    with connect(path) as db:
        db.execute(
            "INSERT INTO conversations(id,channel,owner) VALUES(?,'web',?)",
            (key, owner),
        )
    return key


def mail_conversation(db: Connection, mailbox: str, address: str, mid: str) -> str:
    thread = db.execute(
        "SELECT thread_id FROM gmail_messages WHERE mailbox=? AND message_id=?",
        (mailbox, mid),
    ).fetchone()[0]
    db.execute(
        """INSERT INTO conversations(id,channel,owner,mailbox,thread)
                VALUES(?,'gmail',?,?,?) ON CONFLICT(mailbox,owner,thread) DO NOTHING""",
        (str(uuid4()), address, mailbox, thread),
    )
    return db.execute(
        "SELECT id FROM conversations WHERE mailbox=? AND owner=? AND thread=?",
        (mailbox, address, thread),
    ).fetchone()[0]


def owned(db: Connection, cid: str, owner: str):
    if not db.execute(
        "SELECT 1 FROM conversations WHERE id=? AND owner=? AND channel='web'",
        (cid, owner),
    ).fetchone():
        raise Missing


def upload(
    store: ArtifactStore, cid: str, owner: str, name: str, mime: str, data: bytes
) -> dict:
    if len(data) > store.max_bytes:
        raise StorageError("File exceeds the configured size limit")
    kind = file_type(name, mime)
    validate(kind, data)
    key = str(uuid4())
    directory = store.db.parent / "uploads"
    directory.mkdir(exist_ok=True)
    target = directory / key
    with connect(store.db) as db:
        owned(db, cid, owner)
        stream = target.open("xb")
        try:
            with stream:
                stream.write(data)
            db.execute(
                """INSERT INTO uploads(id,conversation_id,kind,size_bytes,sha256)
                   VALUES(?,?,?,?,?)""",
                (key, cid, kind, len(data), hashlib.sha256(data).hexdigest()),
            )
            db.commit()
        except BaseException:
            target.unlink(missing_ok=True)
            raise
    return {"id": key, "kind": kind, "size_bytes": len(data)}


def register(
    db: Connection,
    run: str,
    cid: str,
    question: str,
    *,
    staged: bool = False,
    rule: Rule | None = None,
    allow_code: bool = False,
    deliver: bool = False,
    prior: str | None = None,
    reuse: bool = False,
    alternative_count: int = 0,
    local_only: bool = False,
):
    state = "waiting" if alternative_count else "staged" if staged else "queued"
    db.execute(
        """INSERT INTO jobs(run_id,conversation_id,state,rule_json,allow_code,deliver,local_only)
                  VALUES(?,?,?,?,?,?,?)""",
        (
            run,
            cid,
            state,
            rule.model_dump_json() if rule else None,
            allow_code,
            deliver,
            local_only,
        ),
    )
    db.execute(
        "INSERT INTO messages(run_id,role,content) VALUES(?,'request',?)",
        (run, question),
    )
    followups.bind(
        db, cid, run, prior, reuse=reuse, alternative_count=alternative_count
    )
    event(db, run, "analysis." + state)
    trace("analysis." + state, run_id=run, conversation_id=cid, parent_run_id=prior)


def local_request(text: str, attachments: list[UUID], parent: UUID | None) -> bool:
    return not parent and len(attachments) == 1 and parse(text) is not None


def submit(
    store: ArtifactStore,
    cid: str,
    owner: str,
    question: str,
    attachments: list[UUID],
    *,
    rule: Rule | None = None,
    allow_code: bool = False,
    parent_run_id: UUID | None = None,
) -> str:
    prior = str(parent_run_id) if parent_run_id else None
    if len(attachments) > MAX_FILES or len(set(attachments)) != len(attachments):
        raise StorageError("Select up to eight distinct inputs")
    inputs = []
    remaining = store.max_bytes
    with connect(store.db) as db:
        owned(db, cid, owner)
        if prior:
            followups.parent(db, cid, prior)
        for aid in attachments:
            row = db.execute(
                "SELECT * FROM uploads WHERE id=? AND conversation_id=?",
                (str(aid), cid),
            ).fetchone()
            if not row:
                raise Missing
            path = store.db.parent / "uploads" / str(aid)
            if path.is_symlink() or not path.is_file() or row["size_bytes"] > remaining:
                raise StorageError("Input unavailable or batch too large")
            with path.open("rb") as stream:
                data = stream.read(remaining + 1)
            if (
                len(data) != row["size_bytes"]
                or hashlib.sha256(data).hexdigest() != row["sha256"]
            ):
                raise StorageError("Upload changed")
            inputs.append((row["kind"], data))
            remaining -= len(data)
    reuse = not inputs and prior is not None
    if reuse:
        inputs = followups.snapshots(store, cid, prior)
    if rule and (len(inputs) != 1 or (rule.kind == "spikes" and not allow_code)):
        raise StorageError(
            "Check needs one input. Spikes require generated code permission"
        )
    with store.input_batch(inputs) as (db, record):
        run = str(record.run_id)
        register(
            db,
            run,
            cid,
            question,
            rule=rule,
            allow_code=allow_code,
            prior=prior,
            reuse=reuse,
            local_only=local_request(question, attachments, parent_run_id),
        )
    return run


def resume(
    path: Path,
    cid: str,
    run: str,
    answer: str,
    *,
    web_only: bool = False,
    local_only: bool = False,
):
    with connect(path) as db:
        if (
            local_only
            and not db.execute(
                "SELECT 1 FROM jobs WHERE run_id=? AND conversation_id=? AND local_only=1",
                (run, cid),
            ).fetchone()
        ):
            raise Conflict
        if (
            web_only
            and db.execute(
                "SELECT 1 FROM conversations WHERE id=? AND channel='gmail'", (cid,)
            ).fetchone()
        ):
            raise Conflict
        respond(db, cid, run, answer)


def respond(
    db: Connection,
    cid: str,
    run: str,
    answer: str,
    *,
    mid: str | None = None,
    stage: bool = False,
    deliver: bool = False,
):
    state = "staged" if stage else "queued"
    row = db.execute(
        """UPDATE jobs SET state=?,lease_until=NULL,delivery_lease=NULL,resume_checkpoint=0,deliver=?
        WHERE run_id=? AND conversation_id=? AND state='waiting' AND revoked=0
        RETURNING input_version""",
        (state, deliver, run, cid),
    ).fetchone()
    if not row:
        raise Conflict
    role = "answer"
    if row["input_version"] is None:
        followups.choose(db, run, answer)
        role = "version_answer"
    db.execute(
        "INSERT INTO messages(run_id,role,content,source_message_id) VALUES(?,?,?,?)",
        (run, role, answer, mid),
    )
    event(db, run, "analysis." + state)
    trace("analysis.answer_" + state, run_id=run, conversation_id=cid)


def enqueue_mail(
    path: Path, box: str, run: str, rule: Rule | None = None, *, deliver: bool = False
):
    if rule and rule.kind == "spikes":
        raise StorageError("Email cannot enable generated code")
    with connect(path) as db:
        if (
            rule
            and db.execute(
                "SELECT 1 FROM messages WHERE run_id=? AND role='answer'", (run,)
            ).fetchone()
        ):
            raise Conflict
        if rule and len(followups.selected(db, run)) != 1:
            raise StorageError("Checks require one table")
        updated = db.execute(
            """UPDATE jobs SET state='queued',rule_json=coalesce(?,rule_json),deliver=?
            WHERE state='staged' AND revoked=0 AND run_id=? AND run_id IN (
              SELECT g.run_id FROM gmail_intake g JOIN gmail_approved_senders a
              ON a.mailbox=g.mailbox AND a.address=g.sender WHERE g.mailbox=? AND g.status='ready'
            )""",
            (rule.model_dump_json() if rule else None, deliver, run, box),
        )
        if not updated.rowcount:
            raise Conflict
        event(db, run, "analysis.queued")
    trace("analysis.queued", run_id=run, channel="gmail")
