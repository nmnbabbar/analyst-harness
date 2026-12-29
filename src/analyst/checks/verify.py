"""Send a candidate to a separate offline validator. The host never parses Parquet."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from analyst.checks.evidence import Evidence, decode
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


def saved_check(
    store: ArtifactStore, request: ExecutionRequest, candidate: UUID, rule: Rule
):
    with connect(store.db) as db:
        row = db.execute(
            "SELECT * FROM checks WHERE attempt_id=?", (str(request.attempt_id),)
        ).fetchone()
    if not row:
        return None
    if (
        row["run_id"] != str(request.run_id)
        or row["source_id"] != str(request.input_ids[0])
        or row["candidate_id"] != str(candidate)
        or row["version"] != 1
        or Rule.model_validate_json(row["rule_json"]) != rule
    ):
        raise StorageError("Saved check does not match the request")
    if row["verdict"] != "pass":
        return row["reason"] or "validator_unavailable", None
    approved = store.verify(request.run_id, UUID(row["approved_id"]))
    if approved.kind != "verified" or approved.file_type != "parquet":
        raise StorageError("Missing approved table")
    evidence = Evidence.model_validate_json(row["evidence_json"])
    return None, {
        "artifact_id": row["approved_id"],
        "check_id": row["check_id"],
        "candidate": False,
        "columns": evidence.summary.columns,
    }


async def verify(
    service: ExecutionService, request: ExecutionRequest, candidate: UUID, rule: Rule
):
    store = service.store
    limit = service.output_limit
    try:
        with TemporaryDirectory(dir=store.db.parent) as temp:
            folder = Path(temp).resolve()
            stage(store, request, candidate, rule, folder)
            saved = saved_check(store, request, candidate, rule)
            if saved is not None:
                return saved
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
