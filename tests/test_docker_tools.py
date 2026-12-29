"""Check recipe packaging and binary transport in the real phase 3 image."""

import os

import pytest


@pytest.mark.skipif(os.getenv("ANALYST_TEST_DOCKER") != "1", reason="Requires Docker")
def test_docker_tools(tmp_path, work):
    item = work.ingest("examples/tickets.csv")
    run = item["run_id"]
    total = work.tool(
        "aggregate", run, item["artifact_id"], column="count", operation="sum"
    )
    assert total["summary"]["preview"] == [{"sum_count": 131}]
    target = tmp_path / "export.xlsx"
    work.tool("export_excel", run, total["artifact_id"], save=target)
    assert target.read_bytes().startswith(b"PK")
