"""Fixed model replies. The graph, storage, script execution and checks use real services."""

import json
import os
from pathlib import Path

import pytest

from analyst.checks.policy import Rule
from analyst.models.gemini import Gemini
from analyst.reporting.render import render
from analyst.storage.db import connect
from examples.phase5 import QUESTION, SOURCE, DemoModel

pytestmark = pytest.mark.skipif(
    os.getenv("ANALYST_TEST_DOCKER") != "1", reason="Requires Docker"
)


@pytest.fixture
def agent(tmp_path, monkeypatch, work):
    monkeypatch.setenv("ANALYST_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GEMINI_API_KEY", "fake-for-test")
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    demo = DemoModel()
    calls = []

    async def generate(self, instruction, context, schema):
        calls.append(context)
        return await demo.generate(instruction, context, schema)

    monkeypatch.setattr(Gemini, "generate", generate)

    return work, calls, demo


def test_reject_repair_then_export(agent, tmp_path, api):
    import openpyxl

    call, calls, _ = agent
    book = tmp_path / "spikes.xlsx"
    page = tmp_path / "spikes.html"
    cid = api.post("/api/v1/conversations").json()["id"]
    chat = f"/api/v1/conversations/{cid}"
    csv = Path("examples/tickets.csv").read_bytes()
    attachment = api.post(
        chat + "/attachments", files={"file": ("tickets.csv", csv, "text/csv")}
    ).json()
    ticket = api.post(
        chat + "/messages",
        json={
            "text": QUESTION,
            "attachment_ids": [attachment["id"]],
            "allow_code": True,
            "check": {"kind": "spikes"},
        },
    )
    assert ticket.status_code == 202
    run_id = ticket.json()["run_id"]
    path = f"/api/v1/analyses/{run_id}"
    assert call.process(run_id)["status"] == "completed"
    run = api.get(path + "/results").json()
    assert api.get(path + "/evidence").json() == run["checks"]
    report = api.get(path + "/report")
    assert report.status_code == 200
    page.write_text(report.text, encoding="utf-8")
    artifact = run["outputs"][-1]["artifact_id"]
    book.write_bytes(api.get(f"/api/v1/artifacts/{artifact}/download").content)
    assert run["repaired"] and len(calls) == 3
    assert calls[2] == {**calls[1], "previous_error": "flag_mismatch"}
    stream = api.get(path + "/events").text
    rows = [
        json.loads(line[6:])
        for line in stream.splitlines()
        if line.startswith("data: ")
    ]
    assert rows[-1]["model_calls"] == 3
    assert [
        r["retry"]
        for r in rows
        if r["event"] == "prepare.started" and r["tool"] == "run_python"
    ] == [0, 1]
    assert [r["rule"] for r in rows if r["event"] == "check.started"] == [
        "spikes",
        "spikes",
    ]
    assert [r["reason"] for r in rows if r["event"] == "check.ready"] == [
        "flag_mismatch",
        None,
    ]
    assert "2026-01-09" not in stream and "import pandas" not in stream
    meta = api.get(path + "/trace").json()
    scripts = [a for a in meta["attempts"] if a["file_type"] == "py"]
    assert [a["verdict"] for a in scripts] == ["reject", "pass"]
    for event in ("prepare.executing", "execute.started", "check.started"):
        assert [r["attempt_id"] for r in rows if r["event"] == event][:2] == [
            a["attempt_id"] for a in scripts
        ]
    replacement = api.get(path + "/trace/scripts/" + scripts[1]["attempt_id"]).json()
    assert replacement["previous_id"] == scripts[0]["attempt_id"]
    assert " >= " in "".join(replacement["diff"]) and " > " in replacement["source"]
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
    saved = call.results(run["run_id"])
    assert saved == run
    other.write_text(render(saved), encoding="utf-8")
    assert other.read_bytes() == page.read_bytes() and len(calls) == 3


def test_missing_day_withholds_files(agent, tmp_path):
    call, calls, _ = agent
    source = tmp_path / "missing.csv"
    source.write_bytes(
        Path("examples/tickets.csv").read_bytes().replace(b"2026-01-09", b"2026-01-10")
    )
    page, book = tmp_path / "warning.html", tmp_path / "blocked.xlsx"
    run = call.ask(QUESTION, source, allow_code=True, check=Rule(kind="spikes"))
    page.write_text(render(run), encoding="utf-8")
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
    run = call.ask("Sum the counts", check=Rule(kind="sum", column="count"))
    page.write_text(render(run), encoding="utf-8")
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
    result = call.ask(QUESTION, allow_code=True, check=Rule(kind="spikes"))
    assert [c["verdict"] for c in result["checks"]] == ["reject", "reject"]
    assert result["error"] == "flag_mismatch" and len(calls) == 3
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
    result = call.analyze(thread, Rule(kind="sum", column="count"))
    assert result["checks"][0]["verdict"] == "pass"
    assert call.results(thread)["checks"][0]["facts"]["value"] == "131"
    assert call.process() is None
    assert len(calls) == 1


def test_restart_after_check_commit(api, work, monkeypatch):
    from test_api import upload
    from test_recovery import crash

    from analyst.sandbox.docker import DockerSandbox
    from analyst.workers.recovery import recover

    chat, payload = upload(api)
    payload["check"] = {"kind": "sum", "column": "count"}
    run = api.post(chat + "/messages", json=payload).json()["run_id"]
    crash(work, run, "check")

    async def unexpected(*args, **kwargs):
        pytest.fail(
            "Recovery repeated a completed model, calculation or validation step"
        )

    monkeypatch.setattr(DockerSandbox, "execute", unexpected)
    monkeypatch.setattr(Gemini, "generate", unexpected)
    recover(work.store.db)
    result = work.process()
    assert result["status"] == "completed"
    assert len(result["checks"]) == 1 and result["checks"][0]["facts"]["value"] == "131"
    with connect(work.store.db) as db:
        assert db.execute("SELECT count(*) FROM attempts").fetchone()[0] == 2
        assert not db.execute("SELECT 1 FROM sandbox_containers").fetchone()
