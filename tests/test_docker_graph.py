"""Real Docker and SQLite with fixed model replies. No API key or quota needed."""

import json
import os

import pytest

from analyst.cli import main
from analyst.models.gemini import Gemini

pytestmark = pytest.mark.skipif(
    os.getenv("ANALYST_TEST_DOCKER") != "1", reason="Requires Docker"
)


@pytest.fixture
def agent(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("ANALYST_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    replies, requests = [], []

    async def generate(self, instruction, context, schema):
        requests.append(context)
        return replies.pop(0)

    monkeypatch.setattr(Gemini, "generate", generate)

    def invoke(*args):
        rc = main(list(map(str, args)))
        output = capsys.readouterr()
        assert rc == 0, output
        return json.loads(output.out)

    return invoke, replies, requests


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
    result = invoke(
        "ask", "Calculate the total and create a workbook", "examples/tickets.csv"
    )
    target = tmp_path / "check.xlsx"
    result = invoke("resume", result["run_id"], "count", "--save", target)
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
    result = invoke(
        "ask", "Median tickets per day", "examples/tickets.csv", "--allow-code"
    )
    assert result["outputs"][0]["candidate"] is True
    assert "preview" not in result["outputs"][0]
    assert result["model_calls"] == 2
