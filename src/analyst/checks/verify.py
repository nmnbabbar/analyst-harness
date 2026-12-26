"""Send a candidate to a separate offline validator. The host never parses Parquet."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from analyst.checks.evidence import decode
from analyst.checks.policy import Rule
from analyst.checks.records import CheckRecord
from analyst.contracts.execution import ExecutionRequest
from analyst.sandbox.docker import SandboxError
from analyst.sandbox.protocol import HEADER_ALLOWANCE
from analyst.sandbox.service import ExecutionService
from analyst.storage import attempts
from analyst.storage.artifacts import ArtifactStore, StorageError
from analyst.storage.db import connect


def stage(
    store: ArtifactStore,
    request: ExecutionRequest,
    candidate: UUID,
    rule: Rule,
    folder: Path,
) -> None:
    (source,) = request.input_ids
    attempts.verify_candidate(store.db, request, candidate)
    for key, kind, name in [
        (source, "input", "data0"),
        (candidate, "candidate", "candidate"),
    ]:
        record, data = store.read(request.run_id, key)
        allowed = {"csv", "xlsx"} if kind == "input" else {"parquet"}
        if record.kind != kind or record.file_type not in allowed:
            raise StorageError("Invalid validator input")
        (folder / f"{name}.{record.file_type}").write_bytes(data)
    # The calculation script, credentials and any previous outputs stay outside.
    (folder / "task.json").write_text(
        json.dumps({"name": "_validate", "rule": rule.model_dump()}), encoding="utf-8"
    )


async def verify(
    service: ExecutionService, request: ExecutionRequest, candidate: UUID, rule: Rule
):
    store = service.store
    limit = service.output_limit
    try:
        with TemporaryDirectory(dir=store.db.parent) as temp:
            folder = Path(temp).resolve()
            stage(store, request, candidate, rule, folder)
            reply = await service.provider.execute(folder, 30, limit + HEADER_ALLOWANCE)
        reason, evidence, table = decode(reply, rule, limit)
    except (SandboxError, OSError, ValueError, RecursionError):
        reason, evidence, table = "validator_unavailable", None, None

    check = CheckRecord(request, candidate, rule, reason, evidence)
    if reason:
        with connect(store.db) as db:
            check.save(db)
        return reason, None
    with store.publish(request.run_id, "parquet", table, checked=True) as (
        db,
        approved,
    ):
        check.save(db, str(approved.artifact_id))
    return None, {
        "artifact_id": str(approved.artifact_id),
        "check_id": check.check_id,
        "candidate": False,
        "columns": evidence.summary.columns,
    }
