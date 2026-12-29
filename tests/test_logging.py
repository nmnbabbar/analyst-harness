"""Exercise the actual worker, HTTP stream and saved download with fixed transports."""

import io
import json
import logging

import pytest
from test_api import BASE, RUNS, submit
from test_graph import CLARIFY, TOTAL, plan, step

from analyst.logging_config import EventFormatter, TerminalFormatter, log

pytest_plugins = ["test_graph"]


@pytest.fixture
def timeline(api, monkeypatch):
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(EventFormatter())
    monkeypatch.setattr(log, "handlers", [handler])
    monkeypatch.setattr(log, "level", logging.INFO)
    return output


def test_request_through_download(api, harness, timeline):
    worker, replies, _, _ = harness
    replies.extend([CLARIFY, plan(TOTAL)])
    chat, run = submit(api)
    path = RUNS + "/" + run
    assert worker.process()["status"] == "waiting"
    api.post(
        chat + "/messages", json={"text": "private answer", "answer_to": run}
    ).raise_for_status()
    assert worker.process()["status"] == "completed"
    api.get(path + "/events").raise_for_status()
    item = api.get(path + "/results").json()["outputs"][0]
    api.get(BASE + "/artifacts/" + item["artifact_id"] + "/download").raise_for_status()
    raw = timeline.getvalue()
    for secret in (
        "private.csv",
        "How many tickets?",
        CLARIFY["question"],
        "private answer",
        "secret-cell",
        "sum_count",
        api.app.state.token,
    ):
        assert secret not in raw
    rows = [json.loads(line) for line in raw.splitlines()]
    events = [r["event"] for r in rows]
    expected = [
        "chat.created",
        "upload.accepted",
        "chat.question",
        "analysis.queued",
        "worker.started",
        "inspect.started",
        "inspect.finished",
        "model.request",
        "model.response",
        "plan.clarification_needed",
        "analysis.waiting",
        "chat.answer",
        "analysis.answer_queued",
        "plan.validated",
        "execute.started",
        "execute.finished",
        "analysis.completed",
        "stream.opened",
        "stream.closed",
        "results.returned",
        "download.sent",
    ]
    assert sorted(expected, key=events.index) == expected
    assert {r["run_id"] for r in rows if "run_id" in r} == {run}
    assert rows[-1]["status"] == 200 and rows[-1]["artifact_id"] == item["artifact_id"]
    assert rows[events.index("execute.finished")]["tool"] == "aggregate"
    assert rows[events.index("analysis.completed")]["duration_ms"] >= 0


def test_retry_and_rejection(api, harness, timeline):
    worker, replies, _, _ = harness
    replies.extend(
        [plan(step(column="bad", operation="sum")), RuntimeError("private-key")]
    )
    submit(api)
    assert worker.process()["status"] == "failed"
    assert api.get(RUNS + "/secret-path/results?token=secret-query").status_code == 422
    raw = timeline.getvalue()
    assert "execute.retry_requested" in raw and "analysis.failed" in raw
    assert "api.results_rejected" in raw
    for value in ("private diagnostic", "private-key", "secret-path", "secret-query"):
        assert value not in raw


def test_terminal_layout():
    record = log.makeRecord(
        "analyst",
        logging.INFO,
        "",
        1,
        "analysis.completed",
        (),
        None,
        extra={
            "run_id": "12345678-0000-4000-8000-000000000000",
            "duration_ms": 1250,
            "prompt": "secret",
        },
    )
    line = TerminalFormatter().format(record)
    assert "ANALYSIS" in line and "Completed" in line and "run 12345678" in line
    assert "1.25 s" in line and "secret" not in line
