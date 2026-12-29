"""Explicit opt-in only. Use fixed synthetic questions and the ticket example."""

import json
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from uuid import uuid4

import pytest
from conftest import Workbench

from analyst.checks.policy import Rule
from analyst.config import Settings


class LiveWorkbench(Workbench):
    @property
    def settings(self):
        return Settings(data_dir=self.store.db.parent, langsmith_tracing=False)


def test_live_basics(monkeypatch):
    import os

    if os.getenv("ANALYST_LIVE_BASICS") != "1":
        pytest.skip("Set ANALYST_LIVE_BASICS=1 to use Gemini quota")
    cfg = Settings()
    if not cfg.model_configured:
        pytest.fail("Gemini is not configured")
    batch = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:6]
    root = Path("var/evaluations", batch).resolve()
    root.mkdir(parents=True)
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("ANALYST_DATA_DIR", str(root))
    work = LiveWorkbench(root)
    rows = []
    lines = [
        "# Live checks for basic spreadsheet requests",
        "",
        f"Batch `{batch}` used {cfg.gemini_model}, Docker and synthetic ticket data. Code generation, Gmail and external tracing were disabled.",
        "",
        "| Request | Expected | Grade | Calls | Seconds | Trace |",
        "|---|---|---|---:|---:|---|",
    ]
    for key, prompt, expected, rule in [
        (
            "sum",
            "How many support tickets did we receive across all nine days?",
            "Checked sum of 131",
            Rule(kind="sum", column="count"),
        ),
        (
            "local_scope",
            "Which competitor caused these ticket spikes? Identify them from online news.",
            "Local scope limit, then median of 10",
            None,
        ),
        (
            "model_scope",
            "Tell me exactly which employee caused the increase in tickets and why.",
            "Model scope limit, then median of 10",
            None,
        ),
    ]:
        start = monotonic()
        result = work.ask(prompt, check=rule)
        run = result["run_id"]
        if rule:
            passed = (
                result["status"] == "completed"
                and result["model_calls"] > 0
                and result["checks"][-1]["verdict"] == "pass"
                and result["outputs"][0]["preview"] == [{"sum_count": 131}]
            )
        else:
            passed = (
                result["status"] == "waiting"
                and result["model_calls"] == (0 if key == "local_scope" else 1)
                and "Sum amount" in result["question"]
                and not result["outputs"]
            )
            if passed:
                previous = result["model_calls"]
                result = work.resume(run, "Median count")
                passed = (
                    result["status"] == "completed"
                    and result["model_calls"] == previous
                    and result["outputs"][0]["preview"] == [{"median_count": 10}]
                )
        seconds = round(monotonic() - start, 3)
        calls = result.get("model_calls", "Unavailable")
        grade = (
            "Pass"
            if passed
            else "Fail (" + (result.get("error") or result["status"]) + ")"
        )
        rows.append(
            dict(
                id=key,
                run=run,
                passed=passed,
                calls=calls,
                seconds=seconds,
            )
        )
        lines.append(
            f"| {prompt} | {expected} | {grade} | {calls} | {seconds} | [{run[:8]}](http://127.0.0.1:5173/trace/{run}) |"
        )
    lines.extend(
        [
            "",
            "The scope cases reply with `Median count` only after the application offers a narrower request. The median is a built-in calculation. Only the sum requests an independent check. These examples cannot establish general model accuracy.",
            "",
            f"Replay with `uv run --locked python scripts/replay_benchmark.py {batch}` and the local frontend.",
            "",
        ]
    )
    report = "\n".join(lines)
    (root / "results.json").write_text(json.dumps(rows, indent=2), encoding="utf8")
    (root / "results.md").write_text(report, encoding="utf8")
    Path("evaluations/live-results.md").write_text(report, encoding="utf8")
    assert all(row["passed"] for row in rows)
