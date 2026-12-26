import json
from pathlib import Path

import pytest

from analyst.cli import main
from analyst.sandbox.docker import SandboxError
from analyst.sandbox.service import ExecutionService
from analyst.storage.artifacts import ArtifactStore, StorageError
from analyst.tools.registry import TOOLS, lookup, register
from analyst.tools.results import unpack


def test_discovery_and_arguments(capsys):
    assert main(["tools"]) == 0
    catalog = json.loads(capsys.readouterr().out)
    assert {item["name"] for item in catalog} == set(TOOLS)
    with pytest.raises(ValueError):
        register(TOOLS["aggregate"], TOOLS["aggregate"])
    with pytest.raises(ValueError):
        lookup("unknown")
    with pytest.raises(ValueError):
        lookup("reconcile").check_args({}, 1)
    with pytest.raises(ValueError):
        lookup("aggregate").check_args(
            {"column": "count", "operation": "sum", "path": "ignored"}, 1
        )


def test_multiple_inputs_scoped_by_run(tmp_path):
    store = ArtifactStore(tmp_path, 65536)
    source = Path("examples/tickets.csv")
    first = store.ingest(source)
    other = store.ingest(source)
    service = ExecutionService(store, None)
    with pytest.raises(StorageError):
        service.prepare_tool(
            first.run_id,
            (first.artifact_id, other.artifact_id),
            "reconcile",
            {"key": "date", "billed": "count", "paid": "count"},
        )


@pytest.mark.parametrize(
    ("tool", "extension"), [("run_python", "py"), ("query_files", "sql")]
)
def test_dynamic_tools_use_existing_script_path(tmp_path, tool, extension):
    store = ArtifactStore(tmp_path, 65536)
    item = store.ingest(Path("examples/tickets.csv"))
    service = ExecutionService(store, None)
    request = service.prepare_tool(
        item.run_id, (item.artifact_id,), tool, {"source": "example"}
    )
    assert store.verify(item.run_id, request.code_id).file_type == extension


def test_reject_mismatched_format():
    with pytest.raises(SandboxError):
        unpack(b'{"rows":1,"columns":["x"],"preview":[]}\nPAR1xxxxPAR1', "png", 1000)


def test_tool_builds_job_with_schema_defaults():
    extension, source = lookup("aggregate").invoke(
        {"column": "count", "operation": "sum"}
    )
    assert extension == "json"
    assert json.loads(source) == {
        "name": "aggregate",
        "args": {"column": "count", "operation": "sum", "group_by": [], "sheet": None},
    }


def test_empty_tool_rejects_extra_arguments():
    service = ExecutionService(None, None)
    with pytest.raises(ValueError):
        service.prepare_tool(None, (None,), "inspect_file", {"path": "unexpected"})
