"""Stage only the artifacts allowed for a single execution attempt."""

import json
from pathlib import Path

from analyst.contracts.execution import ExecutionRequest
from analyst.storage.artifacts import ArtifactStore, StorageError
from analyst.tools.registry import AnalysisTool, lookup

TABLE_TYPES = {"csv", "xlsx", "parquet"}


def stage(
    store: ArtifactStore, request: ExecutionRequest, directory: Path
) -> AnalysisTool | None:
    for index, key in enumerate(request.input_ids):
        item, data = store.read(request.run_id, key)
        if item.kind == "candidate" or item.file_type not in TABLE_TYPES:
            raise StorageError("Artifact cannot be staged")
        (directory / f"data{index}.{item.file_type}").write_bytes(data)

    script, source = store.read(request.run_id, request.code_id)
    if script.kind != "input" or script.file_type not in {"py", "sql", "json"}:
        raise StorageError("Artifact cannot be staged")
    (directory / f"task.{script.file_type}").write_bytes(source)
    if script.file_type != "json":
        return None

    # Revalidate persisted instructions before treating an output as trusted.
    spec = json.loads(source)
    tool = lookup(spec["name"])
    if tool.backend != "recipe":
        raise StorageError("Invalid recipe")
    tool.check_args(spec["args"], len(request.input_ids))
    return tool
