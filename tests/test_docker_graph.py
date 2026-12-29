"""Real Docker and SQLite with fixed model replies. No API key or quota needed."""

import os

import pytest

from analyst.checks.policy import Rule
from analyst.models.gemini import Gemini

pytestmark = pytest.mark.skipif(
    os.getenv("ANALYST_TEST_DOCKER") != "1", reason="Requires Docker"
)


@pytest.fixture
def agent(tmp_path, monkeypatch, work):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("ANALYST_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    replies, requests = [], []

    async def generate(self, instruction, context, schema):
        requests.append(context)
        return replies.pop(0)

    monkeypatch.setattr(Gemini, "generate", generate)

    return work, replies, requests


def test_local_chart_and_clarification(agent, tmp_path, monkeypatch):
    work, _, prompts = agent
    monkeypatch.setenv("GEMINI_API_KEY", "")
    question = "Plot count by date as a line chart."
    waiting = work.ask(question, "examples/payments.csv")
    assert waiting["status"] == "waiting" and waiting["model_calls"] == 0
    assert all(
        name in waiting["question"] for name in ("count", "date", "invoice_id", "paid")
    )
    for result in (
        work.resume(waiting["run_id"], "paid by invoice_id"),
        work.ask(question),
    ):
        assert result["status"] == "completed" and result["model_calls"] == 0
        target = tmp_path / (result["run_id"] + ".png")
        work.export(result, target)
        assert target.read_bytes().startswith(b"\x89PNG")
    assert not prompts


def test_local_total_and_workbook(agent, tmp_path, monkeypatch):
    work, _, prompts = agent
    monkeypatch.setenv("GEMINI_API_KEY", "")
    total = work.ask(
        "What is the sum of the count column?", check=Rule(kind="sum", column="count")
    )
    assert total["checks"][0]["verdict"] == "pass"
    assert total["outputs"][0]["preview"] == [{"sum_count": 131}]
    source = tmp_path / "sales.csv"
    source.write_bytes(b"category,amount\nA,1\nA,2\nB,3\n")
    book = work.ask(
        "Group by category, sum the amount column and export the result to Excel.",
        source,
    )
    assert book["outputs"][0]["preview"] == [
        {"category": "A", "sum_amount": 3},
        {"category": "B", "sum_amount": 3},
    ]
    assert book["outputs"][-1]["type"] == "xlsx"
    assert total["model_calls"] == book["model_calls"] == 0 and not prompts


def test_checked_median(agent, tmp_path):
    from analyst.reporting.render import render

    work, _, calls = agent
    source = tmp_path / "amounts.csv"
    source.write_bytes(b"id,amount\na,10\nb,\nc,1\nd,4\ne,5\n")
    result = work.ask(
        "Median amount", source, check=Rule(kind="median", column="amount")
    )
    assert not calls and result["checks"][0]["verdict"] == "pass"
    assert result["checks"][0]["facts"]["included"] == 4
    assert result["outputs"][0]["preview"] == [{"median_amount": 4.5}]
    assert "Median" in render(result)


def test_agent_excel(agent, tmp_path):
    invoke, replies, requests = agent
    replies.extend(
        [
            {"question": "Which column?"},
            {
                "objective": "Ticket total",
                "steps": [
                    {
                        "id": "sum",
                        "tool": "aggregate",
                        "inputs": ["data0"],
                        "args": {"column": "count", "operation": "sum"},
                        "output": "total",
                    },
                    {
                        "id": "save",
                        "tool": "export_excel",
                        "inputs": ["total"],
                        "args": {},
                        "output": "book",
                    },
                ],
            },
        ]
    )
    result = invoke.ask(
        "Calculate the total and create a workbook", "examples/tickets.csv"
    )
    target = tmp_path / "check.xlsx"
    result = invoke.resume(result["run_id"], "count")
    invoke.export(result, target)
    assert requests[0]["files"]["data0"]["sheets"] == [
        {"sheet": "data", "rows": 9, "columns": ["date", "count"]}
    ]
    assert result["outputs"][-1]["preview"] == [{"sum_count": 131}]
    assert target.read_bytes().startswith(b"PK")


@pytest.mark.parametrize(
    ("tool", "source"),
    [
        ("query_files", "SELECT median(count) AS median FROM data0"),
        (
            "run_python",
            "import pandas as pd\nt=pd.read_csv('/input/data0.csv')\npd.DataFrame({'median':[t['count'].median()]}).to_parquet('/work/result.parquet',index=False)",
        ),
    ],
)
def test_agent_script(agent, tool, source):
    invoke, replies, _ = agent
    replies.extend(
        [
            {
                "objective": "Ticket median",
                "steps": [
                    {
                        "id": "calculate",
                        "tool": tool,
                        "inputs": ["data0"],
                        "args": {"task": "median of count"},
                        "output": "result",
                    }
                ],
            },
            {"source": source},
        ]
    )
    result = invoke.ask(
        "Median tickets per day", "examples/tickets.csv", allow_code=True
    )
    assert result["outputs"][0]["candidate"] is True
    assert "preview" not in result["outputs"][0]
    assert result["model_calls"] == 2


@pytest.mark.parametrize("succeeds", [True, False])
def test_python_execution_retries_only_code(agent, succeeds):
    from test_graph import plan, step

    work, replies, calls = agent
    bad = {"source": "raise ValueError('private diagnostic')"}
    good = {
        "source": (
            "import pandas as pd\n"
            "t = pd.read_csv('/input/data0.csv')\n"
            "t[['count']].median().to_frame().to_parquet('/work/result.parquet')"
        )
    }
    replies.extend(
        [
            plan(step("run_python", task="Find the median")),
            bad,
            good if succeeds else bad,
        ]
    )
    result = work.ask("Median tickets per day", allow_code=True)
    assert result["repaired"] and result["model_calls"] == len(calls) == 3
    assert calls[2] == {**calls[1], "previous_error": "execution_error"}
    assert len(result["plans"]) == 1
    if succeeds:
        assert result["status"] == "completed"
        assert result["outputs"][0]["candidate"] is True
    else:
        assert result["status"] == "failed" and result["error"] == "execution_error"
        assert result["outputs"] == []


def test_replacement_updates_total_and_chart(api, agent):
    from test_graph import TOTAL, plan, step

    work, plans, contexts = agent
    base = "/api/v1"
    chat = base + "/conversations/" + api.post(base + "/conversations").json()["id"]
    parent = None
    charts = []
    for version, total in [(1, 100), (2, 80)]:
        csv = f"month,count\nJan,40\nFeb,{total - 40}\n".encode()
        item = api.post(
            chat + "/attachments", files={"file": ("sales.csv", csv, "text/csv")}
        ).json()
        plans.append(
            plan(TOTAL, step("chart", name="plot", kind="bar", x="month", y="count"))
        )
        payload = {
            "text": "Sum count and chart monthly sales" if not parent else "Update it",
            "attachment_ids": [item["id"]],
            "parent_run_id": parent,
        }
        key = api.post(chat + "/messages", json=payload).json()["run_id"]
        result = work.process(key)
        assert result["outputs"][0]["preview"] == [{"sum_count": total}]
        chart = result["outputs"][1]["artifact_id"]
        url = base + "/artifacts/" + chart + "/download"
        png = api.get(url).content
        assert png.startswith(b"\x89PNG")
        charts.append((url, png))
        state = api.get(base + "/analyses/" + key).json()
        assert state["parent_run_id"] == parent and state["input_version"] == version
        parent = key
    assert charts[0][1] != charts[1][1]
    assert api.get(charts[0][0]).content == charts[0][1]
    assert contexts[1]["history"] == [{"request": "Sum count and chart monthly sales"}]


def test_standalone_gmail_process(tmp_path, work, monkeypatch):
    """Run the actual Gmail entry point with synthetic intake and no network services."""
    import subprocess
    import sys
    import time

    from test_gmail import ADDRESS, BOX, baseline, delivery, fake
    from test_intake import body, message, queue, sheet

    from analyst.gmail import senders
    from analyst.gmail.intake import ingest
    from analyst.services.analysis import status

    monkeypatch.setenv("GEMINI_API_KEY", " ")
    store = work.store
    baseline(store.db)
    senders.change(store.db, BOX, ADDRESS, allow=True)
    queue(store)
    content = message(sheet())
    content["payload"]["parts"][0]["parts"][0]["body"] = body(b"Sum count")
    run = ingest(store, BOX, fake(delivery(), content), queue=True)["ready"][0]
    assert work.process() is None
    child = subprocess.Popen(
        [sys.executable, "-m", "analyst.gmail.main"],
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        end = time.monotonic() + 90
        while time.monotonic() < end and status(store, run)["status"] in (
            "queued",
            "running",
        ):
            assert child.poll() is None, child.communicate()
            time.sleep(0.25)
        result = work.results(run)
        assert result["status"] == "completed" and result["model_calls"] == 0
        assert result["outputs"][0]["preview"] == [{"sum_count": 41}]
    finally:
        if child.poll() is None:
            child.terminate()
        child.communicate(timeout=15)
