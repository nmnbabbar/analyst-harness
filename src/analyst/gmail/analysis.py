"""Run staged email requests using the existing graph and artifact IDs."""

import asyncio
from pathlib import Path
from uuid import UUID

from analyst.config import Settings
from analyst.graph.session import initial_state, invoke
from analyst.graph.state import MAX_FILES, State
from analyst.models.gemini import Gemini
from analyst.sandbox.docker import DockerSandbox
from analyst.sandbox.service import ExecutionService
from analyst.storage.artifacts import ArtifactStore, StorageError
from analyst.storage.db import connect


def ready(path: Path, mailbox: str, run_id: UUID | None = None) -> list[str]:
    with connect(path) as db:
        rows = db.execute(
            """SELECT g.run_id FROM gmail_intake g
               JOIN runs r ON r.run_id=g.run_id
               JOIN gmail_approved_senders a ON a.mailbox=g.mailbox AND a.address=g.sender
               WHERE g.mailbox=? AND g.status='ready' AND g.analysis_status IS NULL
               AND r.status='pending' AND (? IS NULL OR g.run_id=?)
               ORDER BY g.rowid LIMIT 20""",
            (mailbox, str(run_id) if run_id else None, str(run_id) if run_id else None),
        )
        return [row[0] for row in rows]


def staged(path: Path, mailbox: str, thread: str, rule: dict | None) -> State:
    with connect(path) as db:
        row = db.execute(
            """SELECT question FROM gmail_intake WHERE mailbox=? AND run_id=?
               AND status='ready' AND analysis_status IS NULL""",
            (mailbox, thread),
        ).fetchone()
        files = db.execute(
            """SELECT artifact_id FROM artifacts WHERE run_id=? AND kind='input'
               AND file_type IN ('csv','xlsx') ORDER BY rowid""",
            (thread,),
        ).fetchall()
    if not row or not 1 <= len(files) <= MAX_FILES:
        raise StorageError("Unavailable email request or invalid input count")
    if rule and len(files) != 1:
        raise StorageError("Checks require one original table")
    inputs = {f"data{i}": file[0] for i, file in enumerate(files)}
    return initial_state(thread, row[0], inputs, False, rule)


async def _run(
    store: ArtifactStore,
    settings: Settings,
    mailbox: str,
    threads: list[str],
    rule: dict | None,
) -> list[dict]:
    key = settings.gemini_api_key
    if not key or not key.get_secret_value().strip():
        raise StorageError("Set GEMINI_API_KEY in the environment or .env")
    service = ExecutionService(store, DockerSandbox())
    results = []
    async with Gemini(key, settings.gemini_model) as model:
        for thread in threads:
            try:
                initial = staged(store.db, mailbox, thread, rule)
                # Omit trace settings to disable remote tracing for email jobs.
                result = await invoke(service, model, initial=initial)
                summary = {
                    key: result[key] for key in ("run_id", "status", "model_calls")
                }
                if result.get("checks"):
                    summary["checks"] = [c["verdict"] for c in result["checks"]]
                if result.get("error"):
                    summary["error"] = result["error"]
                results.append(summary)
            except (StorageError, TimeoutError) as exc:
                if rule:
                    raise
                results.append(
                    {"run_id": thread, "status": "failed", "error": type(exc).__name__}
                )
    return results


def analyze(
    store: ArtifactStore,
    settings: Settings,
    mailbox: str,
    run_id: UUID | None = None,
    rule: dict | None = None,
) -> list[dict]:
    if rule and not run_id:
        raise StorageError("Select one --run-id for an independent check")
    threads = ready(store.db, mailbox, run_id)
    if not threads:
        return []
    return asyncio.run(_run(store, settings, mailbox, threads, rule))
