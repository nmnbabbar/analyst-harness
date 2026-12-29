"""Case assertions and local benchmark records."""

import json
from pathlib import Path

from benchmark_metrics import CHECKS, TOOLS, summary

CALLS = {
    "L1": 0,
    "L2": 0,
    "L3": 0,
    "P1": 2,
    "P2": 1,
    "P3": 3,
    "C1": 0,
    "C2": 2,
    "R1": 3,
    "R2": 3,
    "V1": 2,
    "V2": 3,
    "G1": 0,
    "G2": 1,
}
ERRORS = {
    "P2": "policy_denied",
    "P3": "execution_error",
    "V1": "date_coverage",
    "V2": "flag_mismatch",
}


def score(key, result, calls, row, work, root, trace):
    assert result["model_calls"] == len(calls) == CALLS[key]
    assert row["error"] == ERRORS.get(key)
    outputs = result["outputs"]
    if key in ERRORS:
        assert not outputs
    else:
        assert result["status"] == "completed"
    assert row["checks"] == CHECKS.get(key, [])
    assert row["tools"] == TOOLS[key]
    if key in {"R1", "P3", "R2", "V2"}:
        assert result["repaired"] and calls == ["plan", "code", "code"]
    if key in {"L1", "C1"}:
        target = root / (key + ".png")
        work.export(result, target)
        assert target.read_bytes().startswith(b"\x89PNG")
    if key in {"L2", "G1", "G2", "C2"}:
        assert outputs[-1]["preview"] == [{"sum_count": 41 if key == "G1" else 131}]
    if key in {"L3", "C2", "R2"}:
        assert outputs[-1]["type"] == "xlsx"
        target = root / (key + ".xlsx")
        work.export(result, target)
        assert target.read_bytes().startswith(b"PK")
    if key == "L3":
        assert outputs[0]["preview"] == [
            {"category": "A", "sum_amount": 3},
            {"category": "B", "sum_amount": 3},
        ]
    if key in {"P1", "R1"}:
        assert outputs[0]["candidate"] and "preview" not in outputs[0]
    if key == "P2":
        assert not set(row["tools"]) - {"inspect_file"}
    if key == "R2":
        facts = result["checks"][-1]["facts"]
        assert facts["alerts"] == 1 and facts["examples"][0]["date"] == "2026-01-09"
    if key == "G2":
        assert trace["replies"] == [{"kind": "result", "status": "sent"}]


def record(root, rows):
    passed = sum(r["passed"] for r in rows)
    lines = [
        "# Phase 10C · Controlled benchmark",
        "",
        f"**{passed} of {len(rows)} evaluated cases passed.** Batch `{root.name}` uses real Docker, fixed model responses and simulated Gmail.",
        "",
        *summary(rows),
        "",
        "## Individual results",
        "",
        "| Case | Grade | Workflow outcome | Seconds | Calls | Tool steps | Checks | Trace |",
        "|---|---|---|---:|---:|---|---|---|",
    ]
    for r in rows:
        link = (
            f"[{r['run'][:8]}](http://127.0.0.1:5173/trace/{r['run']})"
            if r["run"]
            else "Unavailable"
        )
        outcome = r.get("error") or r["status"]
        grade = "Pass" if r["passed"] else "Fail (" + r["failure"] + ")"
        tools = " → ".join(r.get("tools", [])) or "—"
        checks = " → ".join(r.get("checks", [])) or "—"
        lines.append(
            f"| {r['id']} | {grade} | {outcome} | {r['seconds']:.3f} | {r['calls']} | {tools} | {checks} | {link} |"
        )
    lines.extend(
        [
            "",
            "Open the local Trace Explorer with the API pointed at `var/evaluations/"
            + root.name
            + "`. See the [replay guide](../docs/23-benchmark.md).",
            "",
        ]
    )
    report = "\n".join(lines)
    (root / "results.json").write_text(json.dumps(rows, indent=2), encoding="utf8")
    (root / "results.md").write_text(
        report.replace("../docs/", "../../../docs/"), encoding="utf8"
    )
    Path("evaluations/results.md").write_text(report, encoding="utf8")
