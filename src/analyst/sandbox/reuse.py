"""Load a committed attempt only for its exact checkpointed request."""

import json
from uuid import UUID

from analyst.contracts.execution import (
    ExecutionFailure,
    ExecutionRequest,
    ExecutionResult,
)
from analyst.storage.artifacts import ArtifactStore, StorageError
from analyst.storage.db import connect
from analyst.tools.results import Summary, ToolResult


def committed(store: ArtifactStore, request: ExecutionRequest, quarantine: bool):
    with connect(store.db) as db:
        row = db.execute(
            "SELECT * FROM attempts WHERE attempt_id=?", (str(request.attempt_id),)
        ).fetchone()
    if not row:
        return None
    if (
        row["run_id"] != str(request.run_id)
        or row["code_id"] != str(request.code_id)
        or json.loads(row["input_ids"]) != list(map(str, request.input_ids))
    ):
        raise StorageError("Attempt does not match the saved request")
    if row["status"] == "failed" and row["error_code"] != "interrupted":
        return ExecutionFailure(
            attempt_id=request.attempt_id, error_code=row["error_code"]
        )
    if row["status"] != "succeeded" or not row["candidate_id"]:
        raise StorageError("Attempt requires review")
    for key in (*request.input_ids, request.code_id):
        store.verify(request.run_id, key)
    artifact = store.verify(request.run_id, UUID(row["candidate_id"]))
    if artifact.kind == "candidate" and not row["summary_json"]:
        return ExecutionResult(
            attempt_id=request.attempt_id,
            duration_ms=row["duration_ms"],
            candidate_id=artifact.artifact_id,
        )
    if quarantine or artifact.kind != "verified" or not row["summary_json"]:
        raise StorageError("Unexpected stored result type")
    return ToolResult(
        attempt_id=request.attempt_id,
        duration_ms=row["duration_ms"],
        artifact_id=artifact.artifact_id,
        file_type=artifact.file_type,
        summary=Summary.model_validate_json(row["summary_json"]),
    )


def inspection(
    store: ArtifactStore, run: UUID, source: UUID
) -> ExecutionRequest | None:
    # Inspection creates its request inside the graph node, before the first checkpoint.
    with connect(store.db) as db:
        rows = db.execute(
            """SELECT t.attempt_id,t.code_id FROM attempts t JOIN artifacts a ON a.artifact_id=t.code_id
            WHERE t.run_id=? AND t.input_ids=? AND a.file_type='json' ORDER BY t.rowid""",
            (str(run), json.dumps([str(source)])),
        ).fetchall()
    for row in rows:
        code = UUID(row["code_id"])
        _, data = store.read(run, code)
        if json.loads(data).get("name") == "inspect_file":
            return ExecutionRequest(
                run_id=run,
                attempt_id=UUID(row["attempt_id"]),
                code_id=code,
                input_ids=(source,),
            )
    return None
