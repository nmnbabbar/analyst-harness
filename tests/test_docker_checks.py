"""Fixed model replies. The graph, storage, script execution and checks use real services."""

import json
import os
from pathlib import Path

import pytest

from analyst.cli import main
from analyst.models.gemini import Gemini
from analyst.storage.db import connect
from examples.phase5 import QUESTION, SOURCE, DemoModel

pytestmark = pytest.mark.skipif(
    os.getenv("ANALYST_TEST_DOCKER") != "1", reason="Requires Docker"
)


@pytest.fixture
def agent(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ANALYST_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GEMINI_API_KEY", "fake-for-test")
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    demo = DemoModel()
    calls = []

    async def generate(self, instruction, context, schema):
        calls.append(context)
        return await demo.generate(instruction, context, schema)

    monkeypatch.setattr(Gemini, "generate", generate)

    def call(*args, rc=0):
        status = main(list(map(str, args)))
        output = capsys.readouterr()
        assert status == rc, output
        return json.loads(output.out)

    return call, calls, demo


def test_reject_repair_then_export(agent, tmp_path):
    import openpyxl

    call, calls, _ = agent
    book = tmp_path / "spikes.xlsx"
    page = tmp_path / "spikes.html"
    run = call(
        "ask",
        QUESTION,
        "examples/tickets.csv",
        "--check",
        "spikes",
        "--allow-code",
        "--report",
        page,
        "--save",
        book,
    )
    assert run["repaired"] and len(calls) == 4
    assert calls[3]["previous_error"] == "flag_mismatch"
    assert "2026-01-09" not in json.dumps(calls)
    assert [c["verdict"] for c in run["checks"]] == ["reject", "pass"]
    bad, good = run["checks"]
    assert not bad["approved_id"] and "facts" not in bad
    assert (
        good["facts"]["alerts"] == 1
        and good["facts"]["examples"][0]["date"] == "2026-01-09"
    )
    assert good["approved_id"] != good["candidate_id"]
    with connect(tmp_path / "app.sqlite") as db:
        for c in (bad, good):
            assert (
                db.execute(
                    "SELECT kind FROM artifacts WHERE artifact_id=?",
                    (c["candidate_id"],),
                ).fetchone()[0]
                == "candidate"
            )
        inputs = db.execute(
            "SELECT input_ids FROM attempts WHERE attempt_id=?",
            (run["outputs"][-1]["attempt_id"],),
        ).fetchone()
        assert json.loads(inputs[0]) == [good["approved_id"]]
    sheet = openpyxl.load_workbook(book).active
    assert (
        sheet["E8"].value is None
        and sheet["E9"].value is False
        and sheet["E10"].value is True
    )
    assert "1 ticket spike on 2026-01-09" in page.read_text(encoding="utf-8")
    other = tmp_path / "saved.html"
    assert call("status", run["run_id"], "--report", other) == run
    assert other.read_bytes() == page.read_bytes() and len(calls) == 4


def test_missing_day_withholds_files(agent, tmp_path):
    call, calls, _ = agent
    source = tmp_path / "missing.csv"
    source.write_bytes(
        Path("examples/tickets.csv").read_bytes().replace(b"2026-01-09", b"2026-01-10")
    )
    page, book = tmp_path / "warning.html", tmp_path / "blocked.xlsx"
    run = call(
        "ask",
        QUESTION,
        source,
        "--allow-code",
        "--check",
        "spikes",
        "--report",
        page,
        "--save",
        book,
        rc=1,
    )
    assert run["error"] == "date_coverage" and run["outputs"] == [] and len(calls) == 2
    assert run["checks"][0]["verdict"] == "inconclusive"
    assert "missing or repeated dates" in page.read_text(encoding="utf-8")
    assert not book.exists()


def test_scalar_disallows_wrong_operation(agent, tmp_path, monkeypatch):
    call, calls, demo = agent

    async def scripted(instruction, context, schema):
        operation = "count" if len(calls) == 1 else "sum"
        return {
            "objective": "Total",
            "steps": [
                {
                    "id": "a",
                    "tool": "aggregate",
                    "inputs": ["data0"],
                    "args": {"column": "count", "operation": operation},
                    "output": "total",
                }
            ],
        }

    monkeypatch.setattr(demo, "generate", scripted)
    page = tmp_path / "total.html"
    run = call(
        "ask",
        "Sum the counts",
        "examples/tickets.csv",
        "--check",
        "sum",
        "--column",
        "count",
        "--report",
        page,
    )
    assert calls[1]["previous_error"] == "invalid_plan"
    assert run["outputs"][0]["preview"] == [{"sum_count": 131}]
    assert run["checks"][0]["facts"]["value"] == "131"
    assert "<h1>131</h1>" in page.read_text(encoding="utf-8")


def test_second_wrong_answer_blocks_chart(agent, tmp_path, monkeypatch):
    call, calls, demo = agent
    model = DemoModel()

    async def wrong(instruction, context, schema):
        if "tools" in context:
            proposal = await model.generate(instruction, context, schema)
            proposal["steps"][-1].update(
                tool="chart", args={"x": "date", "y": "count", "kind": "bar"}
            )
            return proposal
        return {"source": SOURCE.replace(" > ", " >= ")}

    monkeypatch.setattr(demo, "generate", wrong)
    chart = tmp_path / "blocked.png"
    result = call(
        "ask",
        QUESTION,
        "examples/tickets.csv",
        "--allow-code",
        "--check",
        "spikes",
        "--save",
        chart,
        rc=1,
    )
    assert [c["verdict"] for c in result["checks"]] == ["reject", "reject"]
    assert result["error"] == "flag_mismatch" and len(calls) == 4
    assert not chart.exists() and result["outputs"] == []
    with connect(tmp_path / "app.sqlite") as db:
        assert (
            db.execute(
                "SELECT count(*) FROM artifacts WHERE file_type='png'"
            ).fetchone()[0]
            == 0
        )


def test_checked_email_request(agent, tmp_path, monkeypatch):
    from test_gmail import ADDRESS, BOX, baseline, delivery, fake
    from test_graph import TOTAL, plan
    from test_intake import message, queue, sheet

    from analyst.gmail.intake import ingest
    from analyst.gmail.senders import change
    from analyst.storage.artifacts import ArtifactStore

    call, calls, demo = agent
    monkeypatch.setenv("ANALYST_GMAIL_MAILBOX", BOX)
    store = ArtifactStore(tmp_path, 4096)
    baseline(store.db)
    change(store.db, BOX, ADDRESS, allow=True)
    queue(store)
    mail = message(sheet(Path("examples/tickets.csv").read_bytes()))
    thread = ingest(store, BOX, fake(delivery(), mail))["ready"][0]

    async def total(instruction, context, schema):
        return plan(TOTAL)

    monkeypatch.setattr(demo, "generate", total)
    result = call(
        "gmail", "analyze", "--run-id", thread, "--check", "sum", "--column", "count"
    )
    assert result["analyses"][0]["checks"] == ["pass"]
    assert call("status", thread)["checks"][0]["facts"]["value"] == "131"
    assert call("gmail", "analyze") == {"analyses": []}
    assert len(calls) == 1
