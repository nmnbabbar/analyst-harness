"""Check recipe packaging and binary transport in the real phase 3 image."""

import json
import os

import pytest

from analyst.cli import main


@pytest.mark.skipif(os.getenv("ANALYST_TEST_DOCKER") != "1", reason="Requires Docker")
def test_docker_tools(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ANALYST_DATA_DIR", str(tmp_path))
    assert main(["ingest", "examples/tickets.csv"]) == 0
    item = json.loads(capsys.readouterr().out)
    run = item["run_id"]
    assert (
        main(
            [
                "tool",
                "aggregate",
                run,
                item["artifact_id"],
                "--arg",
                "column=count",
                "--arg",
                "operation=sum",
            ]
        )
        == 0
    )
    total = json.loads(capsys.readouterr().out)
    assert total["summary"]["preview"] == [{"sum_count": 131}]
    target = tmp_path / "export.xlsx"
    assert (
        main(["tool", "export_excel", run, total["artifact_id"], "--save", str(target)])
        == 0
    )
    assert target.read_bytes().startswith(b"PK")
