"""Check denominators and display rounding without Docker or external providers."""

import json
from pathlib import Path

from benchmark_metrics import CHECKS, TOOLS, summary
from benchmark_report import CALLS, record


def case(key, **changes):
    return {
        "id": key,
        "status": "completed",
        "passed": True,
        "run": None,
        "tools": TOOLS[key],
        "checks": CHECKS.get(key, []),
        "calls": CALLS[key],
        "seconds": 1.0,
    } | changes


def test_coverage():
    ids = [
        c["id"]
        for c in json.loads(Path("evaluations/cases.json").read_text(encoding="utf8"))
    ]
    assert len(ids) == len(set(ids))
    assert set(ids) == set(TOOLS) == set(CALLS)
    assert set(CHECKS) <= set(ids)


def test_verdict_sequence_and_wrong_order():
    report = "\n".join(
        summary(
            [
                case("R2", checks=["pass"], passed=False),
                case("L3", tools=["export_excel", "aggregate"], passed=False),
                case("L2"),
                case("P2", status="failed", error="policy_denied"),
            ]
        )
    )
    assert "Cases meeting all expectations | 2/4 (50.0%)" in report
    assert "exact sequence | 3/4 (75.0%)" in report
    assert "verdicts matching expectations | 1/2 (50.0%)" in report
    assert "after a script repair | N/A" in report
    assert "zero model calls | 2/4 (50.0%)" in report


def test_expected_stops_do_not_inflate_repair_rate():
    report = "\n".join(
        summary(
            [
                case("R1", repair_attempted=True),
                case("R2", repair_attempted=True),
                case(
                    "V2", repair_attempted=True, status="failed", error="flag_mismatch"
                ),
                case(
                    "P3",
                    repair_attempted=True,
                    status="failed",
                    error="execution_error",
                ),
                case("V1", status="failed", error="date_coverage"),
            ]
        )
    )
    assert "expectations | 5/5 (100.0%)" in report
    assert "after a script repair | 2/4 (50.0%)" in report


def test_missing_observations():
    report = "\n".join(
        summary([{"id": "L2", "passed": False, "status": "unavailable"}])
    )
    assert "exact sequence | 0/1 (0.0%)" in report
    assert "verdicts matching expectations | 0/1 (0.0%)" in report
    assert "Mean case latency | N/A" in report
    assert "Simulated model calls | N/A" in report
    assert "zero model calls | N/A" in report


def test_nearest_rank():
    pair = [case("L1", seconds=d) for d in (7.697, 7.698)]
    assert "Mean case latency | 7.698 s" in "\n".join(summary(pair))
    rows = [case("L1", seconds=n) for n in range(20, 0, -1)]
    report = "\n".join(summary(rows))
    assert "Mean case latency | 10.500 s" in report
    assert "nearest rank | 19.000 s" in report
    assert "nearest rank | 20.000 s" in "\n".join(summary(rows[:14]))


def test_report_retains_failure(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("evaluations").mkdir()
    root = tmp_path / "batch"
    root.mkdir()
    rows = [case("L1", passed=False, failure="AssertionError", tools=["aggregate"])]
    record(root, rows)
    assert json.loads((root / "results.json").read_text()) == rows
    for path in [root / "results.md", Path("evaluations/results.md")]:
        report = path.read_text(encoding="utf8")
        assert "Fail (AssertionError)" in report
        assert "exact sequence | 0/1 (0.0%)" in report
