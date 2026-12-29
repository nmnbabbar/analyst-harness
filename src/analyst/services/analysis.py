"""Execute a staged request independently of its transport."""

import asyncio
import json
from contextlib import nullcontext
from pathlib import Path
from uuid import UUID

from analyst.config import Settings
from analyst.graph.session import initial_state, invoke
from analyst.graph.state import MAX_FILES
from analyst.logging_config import trace
from analyst.models.gemini import Gemini
from analyst.sandbox.docker import DockerSandbox
from analyst.sandbox.service import ExecutionService
from analyst.services import followups
from analyst.services.requests import Conflict, Missing, event
from analyst.storage.artifacts import ArtifactStore, StorageError
from analyst.storage.db import connect


def execution(store: ArtifactStore, run: str | None = None) -> ExecutionService:
    return ExecutionService(store, DockerSandbox(store.db, run))


async def results(store: ArtifactStore, run: UUID) -> dict:
    return await invoke(execution(store), None, run_id=run)


async def execute(store: ArtifactStore, settings: Settings, run: str) -> dict:
    key = settings.gemini_api_key

    with connect(store.db) as db:
        job = db.execute(
            """SELECT j.*, c.channel FROM jobs j JOIN conversations c ON c.id=j.conversation_id
                          WHERE j.run_id=? AND j.state='running'""",
            (run,),
        ).fetchone()
        if not job:
            raise Conflict
        messages = dict(
            db.execute("SELECT role,content FROM messages WHERE run_id=?", (run,))
        )
        artifacts = followups.selected(db, run)
        history = followups.memory(db, job["conversation_id"], job["parent_run_id"])
    if not 1 <= len(artifacts) <= MAX_FILES:
        raise StorageError("Invalid input count")
    trace(
        "worker.recovering" if job["resume_checkpoint"] else "worker.started",
        run_id=run,
        conversation_id=job["conversation_id"],
        channel=job["channel"],
        version=job["input_version"],
        inputs=len(artifacts),
    )
    initial = None
    if "answer" not in messages:
        inputs = {f"data{i}": row[0] for i, row in enumerate(artifacts)}
        rule = json.loads(job["rule_json"]) if job["rule_json"] else None
        initial = initial_state(
            run,
            messages["request"],
            inputs,
            job["channel"] == "web" and bool(job["allow_code"]),
            rule,
        )

        if history:
            initial["history"] = history

    def notify(name: str, **details):
        with connect(store.db) as db:
            if not db.execute(
                "SELECT 1 FROM jobs WHERE run_id=? AND state='running'", (run,)
            ).fetchone():
                raise Conflict
            event(db, run, name, **details)

    if job["local_only"]:
        provider = nullcontext(None)
    elif key and key.get_secret_value().strip():
        provider = Gemini(key, settings.gemini_model)
    else:
        raise StorageError("Gemini is not configured")
    async with provider as model:
        return await invoke(
            execution(store, run),
            model,
            settings=settings if job["channel"] == "web" else None,
            initial=initial,
            run_id=UUID(run),
            answer=messages.get("answer"),
            notify=notify,
            recovering=bool(job["resume_checkpoint"]),
        )


def status(store: ArtifactStore, run: str) -> dict:
    with connect(store.db) as db:
        row = db.execute(
            """SELECT r.run_id,r.created_at,j.conversation_id,j.parent_run_id,j.input_version,coalesce(j.state,r.status) AS status,
                          j.error FROM runs r LEFT JOIN jobs j USING(run_id) WHERE r.run_id=?""",
            (run,),
        ).fetchone()
    if not row:
        raise Missing
    return dict(row)


def download(store: ArtifactStore, artifact: UUID):
    with connect(store.db) as db:
        row = db.execute(
            """SELECT a.run_id FROM artifacts a JOIN runs r USING(run_id)
                    LEFT JOIN jobs j USING(run_id)
                    WHERE a.artifact_id=? AND a.kind='verified' AND r.status='completed'
                    AND (j.state IS NULL OR j.state='completed')""",
            (str(artifact),),
        ).fetchone()
    if not row:
        raise Missing
    run = UUID(row[0])
    result = asyncio.run(results(store, run))
    if result["status"] != "completed" or not any(
        item["artifact_id"] == str(artifact) and not item["candidate"]
        for item in result["outputs"]
    ):
        raise Missing
    return store.read(run, artifact)


def progress(path: Path, run: str, cursor: int):
    with connect(path) as db:
        db.execute("BEGIN")
        state = db.execute("SELECT state FROM jobs WHERE run_id=?", (run,)).fetchone()
        events = db.execute(
            """SELECT e.*, (SELECT count(*) FROM model_calls WHERE run_id=?) AS model_calls
               FROM events e WHERE run_id=? AND id>? ORDER BY id""",
            (run, run, cursor),
        ).fetchall()
    return state, events


def saved(store: ArtifactStore, run: UUID) -> dict:
    state = status(store, str(run))
    if state["status"] not in {"completed", "failed", "waiting", "pending"}:
        raise Conflict
    if state["status"] == "failed" and state["error"] in {
        "analysis_error",
        "storage_error",
    }:
        raise Conflict
    if state["status"] == "waiting" and state["input_version"] is None:
        with connect(store.db) as db:
            prompt = db.execute(
                "SELECT content FROM messages WHERE run_id=? AND role='version_question'",
                (str(run),),
            ).fetchone()[0]
        return dict(
            run_id=str(run),
            status="waiting",
            question=prompt,
            model_calls=0,
            repaired=False,
            plans=[],
            outputs=[],
        )
    return asyncio.run(results(store, run))
