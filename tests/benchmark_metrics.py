"""Independent expectations for the controlled scenarios and their aggregate scores."""

from decimal import Decimal
from math import ceil
from statistics import mean

TOOLS = {
    "L1": ["chart"],
    "L2": ["aggregate"],
    "L3": ["aggregate", "export_excel"],
    "P1": ["run_python"],
    "P2": [],
    "P3": ["run_python", "run_python"],
    "C1": ["chart"],
    "C2": ["aggregate", "export_excel"],
    "R1": ["run_python", "run_python"],
    "R2": ["run_python", "run_python", "export_excel"],
    "V1": ["run_python"],
    "V2": ["run_python", "run_python"],
    "G1": ["aggregate"],
    "G2": ["aggregate"],
}
CHECKS = {
    "L2": ["pass"],
    "R2": ["reject", "pass"],
    "V1": ["inconclusive"],
    "V2": ["reject", "reject"],
}


def rate(outcomes):
    scores = list(outcomes)
    if not scores:
        return "N/A"
    count = sum(scores)
    return f"{count}/{len(scores)} ({count / len(scores):.1%})"


def summary(rows):
    durations = sorted(r["seconds"] for r in rows if r.get("seconds") is not None)
    calls = [r["calls"] for r in rows if r.get("calls") is not None]
    tools = rate(r.get("tools") == TOOLS[r["id"]] for r in rows)
    checks = rate(r.get("checks") == CHECKS[r["id"]] for r in rows if r["id"] in CHECKS)
    repairs = rate(
        r["status"] == "completed" and not r.get("error")
        for r in rows
        if r.get("repair_attempted")
    )
    success = rate(r["passed"] for r in rows)
    # Respect the recorded millisecond precision at half-millisecond boundaries.
    avg = f"{mean(Decimal(str(d)) for d in durations):.3f} s" if durations else "N/A"
    p95 = f"{durations[ceil(0.95 * len(durations)) - 1]:.3f} s" if durations else "N/A"
    usage = f"{sum(calls)} total, {mean(calls):.2f} per case" if calls else "N/A"
    return [
        "## Aggregate results",
        "",
        "| Metric | Result |",
        "|---|---:|",
        f"| Cases meeting all expectations | {success} |",
        f"| Tool selection accuracy, exact sequence | {tools} |",
        f"| Verification verdicts matching expectations | {checks} |",
        f"| Workflows completed after a script repair | {repairs} |",
        f"| Mean case latency | {avg} |",
        f"| p95 case latency, nearest rank | {p95} |",
        f"| Simulated model calls | {usage} |",
        f"| Cases using zero model calls | {rate(c == 0 for c in calls)} |",
        "| Token usage | Unavailable |",
        "",
        f"Timing covers {len(durations)} cases and model counts cover {len(calls)}. Times include setup, automatic clarification and mail handling. With fewer than 20 observations, nearest-rank p95 equals the slowest case.",
        "",
        "A safe stop can pass. P3 and V2 deliberately repeat the fault after a retry. R1 and R2 receive corrected code. Verification compares the full verdict sequence for each checked case. Tool sequences include retries and required blocks. Fixed replies limit what these scores tell us about live model performance.",
    ]
