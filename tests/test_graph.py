"""Real graph, SQLite and dispatch. The model and Docker transport are deterministic."""

import json
from uuid import uuid4

import pytest

from analyst.checks.policy import Rule
from analyst.models.base import ModelError
from analyst.models.gemini import Gemini
from analyst.sandbox.docker import DockerSandbox, SandboxError
from analyst.services.requests import Conflict, Missing
from analyst.storage.artifacts import StorageError
from analyst.storage.db import connect
from analyst.workers.recovery import checkpoint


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
def harness(tmp_path, monkeypatch, work):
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
        body = {
            "chart": b"\x89PNG\r\n\x1a\nxxxx",
            "export_excel": b"PK\x03\x04xxxxxxxx",
        }.get(spec["name"], b"PAR1xxxxPAR1")
        return json.dumps(fields).encode() + b"\n" + body

    monkeypatch.setattr(Gemini, "generate", reply)
    monkeypatch.setattr(DockerSandbox, "execute", execute)

    return work, replies, requests, jobs


@pytest.mark.parametrize(
    "prompt",
    [
        "Forecast next month",
        "Search the web for sales",
        "Which firm caused the spike? Find it from online news.",
    ],
)
def test_local_scope_fallback(harness, monkeypatch, prompt):
    work, _, prompts, jobs = harness
    monkeypatch.setenv("GEMINI_API_KEY", "")
    waiting = work.ask(prompt, allow_code=True)
    assert waiting["status"] == "waiting" and "Sum amount" in waiting["question"]
    assert jobs == ["inspect_file"]
    result = work.resume(waiting["run_id"], "Total count")
    assert result["status"] == "completed" and not prompts
    assert result["plans"][0]["objective"] == "Total count"
    assert jobs == ["inspect_file", "aggregate"]


@pytest.mark.parametrize(
    "answer,expected",
    [
        ("Average count", None),
        ("Predict again", "unsupported_request"),
        ("Sum missing", "missing_columns"),
    ],
)
def test_model_scope_fallback(harness, answer, expected):
    work, replies, prompts, jobs = harness
    replies.append({"unsupported": True})
    waiting = work.ask("What will sales look like tomorrow?")
    result = work.resume(waiting["run_id"], answer)
    assert len(prompts) == 1 and result.get("error") == expected
    if expected:
        assert result["outputs"] == [] and jobs == ["inspect_file"]
    else:
        assert result["plans"][0]["steps"][0]["args"]["operation"] == "mean"


def test_clarification_cannot_request_an_upload(harness):
    work, replies, prompts, jobs = harness
    replies.append(
        {"question": "Please provide the file containing employee information."}
    )
    waiting = work.ask("Who caused the spike?")
    assert "Sum amount" in waiting["question"]
    result = work.resume(waiting["run_id"], "Median count")
    assert result["plans"][0]["steps"][0]["args"]["operation"] == "median"
    assert jobs == ["inspect_file", "aggregate"] and len(prompts) == 1


def test_scope_cannot_override_check_or_execute_mixed_plan(harness):
    work, replies, prompts, jobs = harness
    replies.append({"unsupported": True, **plan(TOTAL)})
    for result in (
        work.ask(),
        work.ask("Predict totals", check=Rule(kind="sum", column="count")),
    ):
        assert result["error"] == "unsupported_request" and not result["outputs"]
    assert jobs == ["inspect_file", "inspect_file"] and len(prompts) == 1


def test_resume_once_and_read_without_key(harness, monkeypatch, tmp_path):
    run, replies, requests, jobs = harness
    replies.extend([CLARIFY, plan(TOTAL)])
    waiting = run.ask()
    assert waiting["status"] == "waiting" and waiting["question"] == CLARIFY["question"]
    key = waiting["run_id"]
    assert run.results(key) == waiting
    with pytest.raises(Missing):
        run.resume(str(uuid4()), "count")
    done = run.resume(key, "count")
    assert requests[1]["answer"] == "count"
    assert done["status"] == "completed" and done["model_calls"] == 2
    with pytest.raises(Conflict):
        run.resume(key, "again")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert run.results(key) == done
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
    result = run.ask()
    assert result["repaired"] and len(result["plans"]) == 2
    assert jobs == ["inspect_file", "normalize", "aggregate", "aggregate"]
    assert requests[1]["previous_error"] == "invalid_arguments"
    assert "private diagnostic" not in json.dumps(requests)
    assert "131" not in json.dumps(requests)
    assert result["outputs"][-1]["preview"] == [{"sum_count": 131}]


@pytest.mark.parametrize(
    "bad",
    [
        step("unregistered"),
        SCRIPT,
        pytest.param(step("run_python", task="Find the median"), id="python-disabled"),
    ],
)
def test_policy_denial_stops_whole_plan(harness, bad):
    run, replies, _, jobs = harness
    replies.append(plan(step("normalize", name="clean"), bad))
    assert run.ask()["error"] == "policy_denied"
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
    run, replies, prompts, jobs = harness
    replies.extend([plan(bad), plan(bad)])
    result = run.ask()
    assert result["model_calls"] == 2 and result["error"] == "invalid_plan"
    reasons = checkpoint(run.store.db, result["run_id"]).values["validation_errors"]
    expected = prompts[1]["validation_reason"]
    assert expected in {"unknown_input", "operation_literal_error", "duplicate_output"}
    assert reasons == [{"call": i, "reason": expected} for i in (1, 2)]
    assert jobs == ["inspect_file"]


@pytest.mark.parametrize(
    ("request_text", "tools"),
    [
        ("What is the sum of the count column?", ["aggregate"]),
        ("Plot count by date as a line chart.", ["chart"]),
        (
            "Group by date, sum the count column and export the result to Excel.",
            ["aggregate", "export_excel"],
        ),
    ],
)
def test_local_recipes(harness, request_text, tools):
    work, _, prompts, jobs = harness
    result = work.ask(request_text)
    assert result["status"] == "completed" and result["model_calls"] == 0
    assert not prompts and jobs == ["inspect_file", *tools]
    if tools == ["chart"]:
        assert result["plans"][0]["steps"][0]["args"] == {
            "x": "date",
            "y": "count",
            "kind": "line",
        }
    with connect(work.store.db) as db:
        assert not db.execute("SELECT 1 FROM model_calls").fetchone()


def test_local_failure_does_not_trigger_model_repair(harness):
    work, _, prompts, jobs = harness
    waiting = work.ask("Plot paid by invoice_id as a line chart.")
    assert waiting["status"] == "waiting"
    result = work.resume(waiting["run_id"], "amount by date")
    assert result["error"] == "missing_columns" and result["model_calls"] == 0
    assert jobs == ["inspect_file"] and not prompts


def test_missing_reference_in_freeform_plan_stops_before_execution(harness):
    work, replies, prompts, jobs = harness
    replies.append(plan(step("chart", kind="line", x="date", y="revenue")))
    result = work.ask("Could you visualize revenue over time?")
    assert result["status"] == "waiting" and "revenue" in result["question"]
    assert len(prompts) == 1 and jobs == ["inspect_file"]


def test_local_plan_preserves_check(harness):
    work, _, prompts, jobs = harness
    result = work.ask("sum count", check=Rule(kind="max", column="count"))
    assert result["error"] == "check_conflict"
    assert result["model_calls"] == 0 and not prompts and jobs == ["inspect_file"]


def test_local_recipe_rejection_stays_local(harness, monkeypatch):
    work, _, prompts, jobs = harness
    execute = DockerSandbox.execute

    async def reject(self, directory, seconds, limit):
        response = await execute(self, directory, seconds, limit)
        if jobs[-1] == "chart":
            return b'{"error":"private diagnostic"}\n'
        return response

    monkeypatch.setattr(DockerSandbox, "execute", reject)
    result = work.ask("Plot count by date as a line chart.")
    assert result["error"] == "invalid_arguments" and not result["repaired"]
    assert result["model_calls"] == 0 and not prompts
    assert jobs == ["inspect_file", "chart"]


def test_validation_details_exclude_untrusted_fields(harness):
    work, replies, prompts, _ = harness
    replies.extend([plan(step(**{"secret-key": "secret-value"})), plan(TOTAL)])
    result = work.ask()
    assert result["status"] == "completed"
    reasons = checkpoint(work.store.db, result["run_id"]).values["validation_errors"]
    assert "secret-" not in json.dumps([reasons, prompts])


def test_generated_sql_is_quarantined(harness, tmp_path):
    run, replies, requests, jobs = harness
    sql = "SELECT median(count) FROM data0"
    replies.extend([plan(SCRIPT), {"source": sql}])
    result = run.ask(allow_code=True)
    output = result["outputs"][0]
    assert output["candidate"] and "preview" not in output
    assert jobs == ["inspect_file", sql]
    assert requests[1]["files"][0]["path"] == "/input/data0.csv"
    assert sql.encode() not in (tmp_path / "checkpoints.sqlite").read_bytes()
    target = tmp_path / "out.parquet"
    with pytest.raises(StorageError):
        run.export(result, target)
    assert not target.exists()


def test_script_repair_fits_budget_after_clarification(harness, monkeypatch):
    work, replies, prompts, jobs = harness
    original = DockerSandbox.execute

    async def execute(self, directory, seconds, limit):
        if (directory / "task.sql").exists() and len(prompts) == 3:
            raise SandboxError("execution_error")
        return await original(self, directory, seconds, limit)

    monkeypatch.setattr(DockerSandbox, "execute", execute)
    corrected = "SELECT median(count) FROM data0"
    replies.extend(
        [
            {"question": "Which column?"},
            plan(SCRIPT),
            {"source": "SELECT median(missing) FROM data0"},
            {"source": corrected},
        ]
    )
    paused = work.ask("Find the median", allow_code=True)
    result = work.resume(paused["run_id"], "count")
    assert result["status"] == "completed" and result["repaired"]
    assert result["model_calls"] == len(prompts) == 4
    assert prompts[3] == {**prompts[2], "previous_error": "execution_error"}
    assert jobs == ["inspect_file", corrected]
    assert result["outputs"][0]["candidate"]


def test_model_budget_survives_resume(harness):
    run, replies, _, jobs = harness
    replies.extend(
        [CLARIFY, plan(SCRIPT), ModelError("invalid_model_response"), plan(SCRIPT)]
    )
    paused = run.ask(allow_code=True)
    result = run.resume(paused["run_id"], "count")
    assert result["error"] == "model_call_limit" and result["model_calls"] == 4
    assert jobs == ["inspect_file"]


def test_rate_limit_stops_without_retry(harness, tmp_path):
    run, replies, _, jobs = harness
    replies.append(ModelError("model_rate_limited"))
    result = run.ask()
    assert result["error"] == "model_rate_limited"
    with connect(tmp_path / "app.sqlite") as db:
        assert db.execute("SELECT status FROM runs").fetchone()[0] == "failed"
    assert jobs == ["inspect_file"]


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
    monkeypatch.setenv("ANALYST_TRACE_CONTENT", str(content))
    thread = run.ask()["run_id"]
    run.resume(thread, "private-answer")
    run.results(thread)
    assert len([r for r in creates if not r.get("parent_run_id")]) == 2
    assert any(r["name"] == "plan" for r in creates)
    assert all(r["address"] == "lrn:agents/harness/environments/local" for r in creates)
    assert all(r["extra"]["metadata"]["thread_id"] == thread for r in creates)
    assert len(creates) == len(updates)
    payload = json.dumps(creates + updates, default=str)
    for text in ("How many tickets?", CLARIFY["question"], "private-answer"):
        assert (text in payload) == content
    for private in (
        "secret-cell",
        "fake-key-for-tests",
        "fake-trace-key",
    ):
        assert private not in payload
