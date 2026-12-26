"""Real graph, SQLite and dispatch. The model and Docker transport are deterministic."""

import json
from uuid import uuid4

import pytest

from analyst.cli import main
from analyst.models.base import ModelError
from analyst.models.gemini import Gemini
from analyst.sandbox.docker import DockerSandbox
from analyst.storage.db import connect


def step(tool="aggregate", input_name="data0", name="total", **args):
    return {
        "id": name,
        "tool": tool,
        "inputs": [input_name],
        "output": name,
        "args": args,
    }


def plan(*steps):
    return {"objective": "Count tickets", "steps": list(steps)}


TOTAL = step(column="count", operation="sum")
SCRIPT = step("query_files", task="Find the median")
CLARIFY = {"question": "Which column should I add?"}


@pytest.fixture
def harness(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("ANALYST_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-for-tests")
    replies, requests, jobs = [], [], []

    async def reply(self, instruction, context, schema):
        requests.append(context)
        response = replies.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    async def execute(self, directory, seconds, limit):
        if not (directory / "task.json").exists():
            jobs.append(next(directory.glob("task.*")).read_text())
            return b"PAR1xxxxPAR1"
        spec = json.loads((directory / "task.json").read_bytes())
        jobs.append(spec["name"])
        if spec["args"].get("column") == "bad":
            return b'{"error":"private diagnostic"}\n'
        fields = {"rows": 1, "columns": ["sum_count"], "preview": [{"sum_count": 131}]}
        if spec["name"] == "inspect_file":
            fields["sheets"] = [
                {"sheet": "data", "rows": 9, "columns": ["date", "count"]}
            ]
            fields["preview"] = [{"private": "secret-cell"}]
        return json.dumps(fields).encode() + b"\nPAR1xxxxPAR1"

    monkeypatch.setattr(Gemini, "generate", reply)
    monkeypatch.setattr(DockerSandbox, "execute", execute)

    def run(*args, code=0):
        rc = main(list(args))
        output = capsys.readouterr()
        assert "fake-key-for-tests" not in output.err
        assert rc == code, output
        return json.loads(output.out) if output.out else None

    return run, replies, requests, jobs


ASK = ("ask", "How many tickets?", "examples/tickets.csv")


def test_resume_once_and_read_without_key(harness, monkeypatch, tmp_path):
    run, replies, requests, jobs = harness
    replies.extend([CLARIFY, plan(TOTAL)])
    waiting = run(*ASK)
    assert waiting["status"] == "waiting" and waiting["question"] == CLARIFY["question"]
    key = waiting["run_id"]
    assert run("status", key) == waiting
    assert run("resume", str(uuid4()), "count", code=1) is None
    done = run("resume", key, "count")
    assert requests[1]["answer"] == "count"
    assert done["status"] == "completed" and done["model_calls"] == 2
    assert run("resume", key, "again", code=1) is None
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert run("status", key) == done
    assert jobs == ["inspect_file", "aggregate"]
    payload = json.dumps(requests)
    for text in (
        "secret-cell",
        "examples/tickets.csv",
        key,
        "fake-key-for-tests",
        "query_files",
    ):
        assert text not in payload
    checkpoint = (tmp_path / "checkpoints.sqlite").read_bytes()
    assert b"secret-cell" not in checkpoint and b"fake-key-for-tests" not in checkpoint


def test_repair_reuses_completed_table(harness):
    run, replies, requests, jobs = harness
    replies.extend(
        [
            plan(
                step("normalize", name="clean"),
                step(input_name="clean", column="bad", operation="sum"),
            ),
            plan(step(input_name="clean", column="count", operation="sum")),
        ]
    )
    result = run(*ASK)
    assert result["repaired"] and len(result["plans"]) == 2
    assert jobs == ["inspect_file", "normalize", "aggregate", "aggregate"]
    assert requests[1]["previous_error"] == "invalid_arguments"
    assert "private diagnostic" not in json.dumps(requests)
    assert "131" not in json.dumps(requests)
    assert result["outputs"][-1]["preview"] == [{"sum_count": 131}]


@pytest.mark.parametrize("bad", [step("unregistered"), SCRIPT])
def test_policy_denial_stops_whole_plan(harness, bad):
    run, replies, _, jobs = harness
    replies.append(plan(step("normalize", name="clean"), bad))
    assert run(*ASK, code=1)["error"] == "policy_denied"
    assert jobs == ["inspect_file"]


@pytest.mark.parametrize(
    "bad",
    [
        step(input_name="unknown", column="count", operation="sum"),
        step(column="count", operation="bad"),
        step("normalize", name="data0"),
    ],
)
def test_invalid_plan_repair_exhausted(harness, bad):
    run, replies, _, jobs = harness
    replies.extend([plan(bad), plan(bad)])
    result = run(*ASK, code=1)
    assert result["model_calls"] == 2 and result["error"] == "invalid_plan"
    assert jobs == ["inspect_file"]


def test_generated_sql_is_quarantined(harness, tmp_path):
    run, replies, requests, jobs = harness
    sql = "SELECT median(count) FROM data0"
    replies.extend([plan(SCRIPT), {"source": sql}])
    result = run(*ASK, "--allow-code")
    output = result["outputs"][0]
    assert output["candidate"] and "preview" not in output
    assert jobs == ["inspect_file", sql]
    assert requests[1]["files"][0]["path"] == "/input/data0.csv"
    assert sql.encode() not in (tmp_path / "checkpoints.sqlite").read_bytes()
    target = tmp_path / "out.parquet"
    run("status", result["run_id"], "--save", str(target), code=1)
    assert not target.exists()


def test_model_budget_survives_resume(harness):
    run, replies, _, jobs = harness
    replies.extend(
        [CLARIFY, plan(SCRIPT), ModelError("invalid_model_response"), plan(SCRIPT)]
    )
    paused = run(*ASK, "--allow-code")
    result = run("resume", paused["run_id"], "count", code=1)
    assert result["error"] == "model_call_limit" and result["model_calls"] == 4
    assert jobs == ["inspect_file"]


def test_rate_limit_stops_without_retry(harness, tmp_path):
    run, replies, _, jobs = harness
    replies.append(ModelError("model_rate_limited"))
    result = run(*ASK, code=1)
    assert result["error"] == "model_rate_limited"
    with connect(tmp_path / "app.sqlite") as db:
        assert db.execute("SELECT status FROM runs").fetchone()[0] == "failed"
    assert jobs == ["inspect_file"]


def test_missing_key_does_not_ingest(harness, monkeypatch, tmp_path):
    run, _, _, jobs = harness
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert run(*ASK, code=1) is None
    assert jobs == [] and not list((tmp_path / "artifacts").iterdir())


@pytest.mark.parametrize("content", [False, True])
def test_langsmith_traces(harness, monkeypatch, content):
    from functools import partial

    from analyst.graph import tracing

    run, replies, _, _ = harness
    replies.extend([CLARIFY, plan(TOTAL)])
    creates, updates = [], []

    def capture_create(self, payload, **kwargs):
        creates.append(payload)

    def capture_update(self, payload, **kwargs):
        updates.append(payload)

    client = tracing.AnalysisClient
    monkeypatch.setattr(client, "_create_run", capture_create)
    monkeypatch.setattr(client, "_update_run", capture_update)
    monkeypatch.setattr(
        tracing, "AnalysisClient", partial(client, auto_batch_tracing=False)
    )
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", "fake-trace-key")
    monkeypatch.setenv("LANGSMITH_AGENT_ID", "harness")
    monkeypatch.setenv("LANGSMITH_AGENT_ENVIRONMENT", "local")
    monkeypatch.setenv("ANALYST_TRACE_CONTENT", "false")
    flags = ["--trace-content"] if content else []
    thread = run(*ASK, *flags)["run_id"]
    run("resume", thread, "private-answer", *flags)
    run("status", thread)
    assert len([r for r in creates if not r.get("parent_run_id")]) == 2
    assert any(r["name"] == "plan" for r in creates)
    assert all(r["address"] == "lrn:agents/harness/environments/local" for r in creates)
    assert all(r["extra"]["metadata"]["thread_id"] == thread for r in creates)
    assert len(creates) == len(updates)
    payload = json.dumps(creates + updates, default=str)
    for text in (ASK[1], CLARIFY["question"], "private-answer"):
        assert (text in payload) == content
    for private in (
        "secret-cell",
        "fake-key-for-tests",
        "fake-trace-key",
    ):
        assert private not in payload
