"""Claim queued analyses and persist their outcomes. Recovery owns expired claims."""

import asyncio
import logging
from pathlib import Path
from time import monotonic

from analyst.config import Settings
from analyst.logging_config import elapsed, trace
from analyst.services import analysis
from analyst.services.requests import event
from analyst.storage.artifacts import ArtifactStore, StorageError
from analyst.storage.db import connect
from analyst.workers.recovery import recover


def claim(
    path: Path,
    run: str | None = None,
    *,
    mailbox: str | None = None,
    local_only: bool = False,
) -> str | None:
    with connect(path) as db:
        row = db.execute(
            """UPDATE jobs SET state='running',lease_until=unixepoch()+300
                          WHERE run_id=(SELECT j.run_id FROM jobs j JOIN conversations c ON c.id=j.conversation_id
                          WHERE j.state='queued' AND c.channel=? AND c.mailbox IS ?
                          AND (?=0 OR j.local_only=1)
                          AND (? IS NULL OR j.run_id=?) ORDER BY j.rowid LIMIT 1)
                          RETURNING run_id""",
            ("web" if mailbox is None else "gmail", mailbox, local_only, run, run),
        ).fetchone()
        if row:
            event(db, row[0], "analysis.started")
            return row[0]
    return None


def finish(path: Path, run: str, result: dict, started: float):
    state = result["status"]
    with connect(path) as db:
        updated = db.execute(
            """UPDATE jobs SET state=?,error=?,lease_until=NULL,resume_checkpoint=0
                       WHERE run_id=? AND state='running'""",
            (state, result.get("error"), run),
        )
        if not updated.rowcount:
            trace("worker.claim_lost", level=logging.WARNING, run_id=run)
            return
        if state == "waiting":
            db.execute(
                "INSERT INTO messages(run_id,role,content) VALUES(?,'clarification',?)",
                (run, result["question"]),
            )
        if state == "failed":
            db.execute(
                "UPDATE runs SET status='failed' WHERE run_id=? AND status='pending'",
                (run,),
            )
        event(db, run, "analysis." + state)
    trace(
        "analysis." + state,
        run_id=run,
        duration_ms=elapsed(started),
        outputs=len(result.get("outputs", [])),
        reason=result.get("error"),
        level=logging.ERROR if state == "failed" else logging.INFO,
    )


async def run_one(
    store: ArtifactStore,
    settings: Settings,
    run: str | None = None,
    *,
    mailbox: str | None = None,
) -> dict | None:
    thread = claim(
        store.db,
        run,
        mailbox=mailbox,
        local_only=not settings.model_configured,
    )
    if thread is None:
        return None
    started = monotonic()
    try:
        result = await analysis.execute(store, settings, thread)
    except Exception as exc:
        # A provider exception can contain credentials or data. Store only stable codes.
        code = "storage_error" if isinstance(exc, StorageError) else "analysis_error"
        result = {"run_id": thread, "status": "failed", "error": code}
    finish(store.db, thread, result, started)
    return result


def process_one(
    store: ArtifactStore, settings: Settings, *, mailbox: str | None = None
) -> bool:
    # A dedicated thread gives subprocess jobs a Proactor loop on Windows,
    # including when Uvicorn's reloader uses a selector loop.
    with connect(store.db) as db:
        states = {
            row[0]
            for row in db.execute(
                """SELECT DISTINCT j.state FROM jobs j JOIN conversations c ON c.id=j.conversation_id
               WHERE c.channel=? AND c.mailbox IS ? AND
               ((j.state='running' AND j.lease_until<=unixepoch()) OR
                (j.state='queued' AND (? OR j.local_only=1)))""",
                (
                    "web" if mailbox is None else "gmail",
                    mailbox,
                    settings.model_configured,
                ),
            )
        }
    if "running" in states:
        recover(store.db, mailbox=mailbox)
    elif not states:
        return False
    return asyncio.run(run_one(store, settings, mailbox=mailbox)) is not None
