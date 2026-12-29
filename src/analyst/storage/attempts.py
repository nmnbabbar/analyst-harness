"""Persist attempt lifecycle changes alongside their output artifacts."""

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from analyst.contracts.execution import ExecutionRequest
from analyst.storage.artifacts import StorageError
from analyst.storage.db import connect


def begin(path: Path, request: ExecutionRequest) -> None:
    attempt = str(request.attempt_id)
    with connect(path) as db:
        db.execute(
            """INSERT INTO attempts(attempt_id,run_id,code_id,input_ids,started_at,status)
                      VALUES(?,?,?,?,?,'running')""",
            (
                attempt,
                str(request.run_id),
                str(request.code_id),
                json.dumps(list(map(str, request.input_ids))),
                datetime.now(UTC).isoformat(),
            ),
        )


def succeed(
    db: sqlite3.Connection,
    attempt_id: UUID,
    duration: int,
    artifact_id: UUID,
    summary_json: str | None,
) -> None:
    # The caller owns the transaction that publishes the artifact.
    updated = db.execute(
        """UPDATE attempts SET status='succeeded',duration_ms=?,candidate_id=?,summary_json=?
                   WHERE attempt_id=? AND status='running'""",
        (
            duration,
            str(artifact_id),
            summary_json,
            str(attempt_id),
        ),
    )

    if updated.rowcount != 1:
        raise StorageError("Attempt no longer active")


def fail(path: Path, attempt_id: UUID, duration: int, error: str) -> None:
    with connect(path) as db:
        db.execute(
            """UPDATE attempts SET status='failed',duration_ms=?,error_code=?
                      WHERE attempt_id=? AND status='running'""",
            (duration, error, str(attempt_id)),
        )


def summary_json(
    db: sqlite3.Connection, run_id: str, attempt_id: str, artifact_id: str
) -> str:
    row = db.execute(
        """SELECT summary_json FROM attempts
           WHERE run_id=? AND attempt_id=? AND candidate_id=?""",
        (run_id, attempt_id, artifact_id),
    ).fetchone()
    if not row or not row["summary_json"]:
        raise StorageError("Missing result metadata")
    return row["summary_json"]


def verify_candidate(path: Path, request: ExecutionRequest, candidate: UUID) -> None:
    """Require a successful attempt linking this exact input to the candidate."""
    with connect(path) as db:
        job = db.execute(
            """SELECT input_ids FROM attempts
          WHERE attempt_id=? AND run_id=? AND candidate_id=? AND status='succeeded'""",
            (str(request.attempt_id), str(request.run_id), str(candidate)),
        ).fetchone()
    if not job or json.loads(job["input_ids"]) != [
        str(key) for key in request.input_ids
    ]:
        raise StorageError("Check does not match the attempt")
