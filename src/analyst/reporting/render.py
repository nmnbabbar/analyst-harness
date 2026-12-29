"""Render local, self-contained HTML. Never render model prose or candidate previews."""

from html import escape

from analyst.storage.artifacts import StorageError

STYLE = """
*{box-sizing:border-box}body{background:#f3f5f2;color:#182f34;margin:0;font:16px/1.55 "Segoe UI",sans-serif}
main{max-width:920px;margin:auto;padding:32px 5vw 50px}header,footer{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
header,small,footer{font-size:12px;letter-spacing:1px;font-weight:600;color:#416463}
header{border-bottom:1px solid #c5d6ce;padding-bottom:14px}h1{font:600 clamp(30px,5vw,48px)/1.13 Georgia,serif;margin:26px 0 10px}
p{margin:8px 0 18px}h2{font-size:19px;margin:0 0 10px}
section{padding:20px;background:white;border:1px solid #d6e0da;border-radius:12px;margin:18px 0}
.pass{color:#076052}.warn{color:#994510}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{padding:8px 5px;text-align:right;border-bottom:1px solid #dde5df}th:first-child,td:first-child{text-align:left}
figure{margin:0}.plot{display:flex;height:190px;gap:1%;align-items:end;border-bottom:1px solid #b3c8c2}
.bar{flex:1;background:#acbfba;border-radius:4px 4px 0 0;min-height:2px;position:relative}
.checked{background:#21766c}.alert{background:#ba511c}.bar b{position:absolute;bottom:100%;width:100%;text-align:center;font-size:13px}
figcaption{display:flex;justify-content:space-between;font-size:13px;color:#43605b}
.meta{font:13px/1.7 Consolas,monospace;overflow-wrap:anywhere}details{margin-top:14px}summary{cursor:pointer}
.scroll{overflow-x:auto}footer{letter-spacing:0}h1,p{overflow-wrap:anywhere}
@media print{body{background:white}section{break-inside:avoid}*{print-color-adjust:exact}}
"""

REASONS = {
    "date_coverage": "Supply at least eight consecutive days with exactly one row per date. Check for missing or repeated dates.",
    "invalid_daily_input": "Use date and count columns with valid dates and nonnegative whole numbers.",
    "flag_mismatch": "The proposed flags did not match the strict threshold rule.",
    "baseline_mismatch": "The proposed baseline or threshold failed the independent check.",
    "source_mismatch": "The proposed dates or counts differed from the source.",
    "value_mismatch": "The reported value differed from the independent calculation.",
    "wrong_shape": "The table did not match the expected columns or row count.",
    "invalid_plan": "The plan failed validation. Check the requested rule and column.",
    "validator_unavailable": "The independent check could not finish.",
    "empty_values": "The selected column had no populated values.",
}


def spike_report(facts):
    n = facts["alerts"]
    title = f"{n} ticket spike{'s' if n != 1 else ''}"
    if n == 1:
        title += f" on {escape(facts['examples'][0]['date'])}"
    trend = facts["trend"]
    scale = max(1, max(row["count"] for row in trend))
    bars = []
    for row in trend:
        color = {True: "alert", False: "checked", None: ""}[row["flag"]]
        label = f"<b>{row['count']}</b>" if len(trend) <= 12 else ""
        bars.append(
            f'<div class="bar {color}" title="{escape(row["date"])} · {row["count"]}" '
            f'style="height:{row["count"] / scale * 85:.3f}%">{label}</div>'
        )
    # Include early alerts when the chart only shows the most recent dates.
    rows = {
        row["date"]: row for row in facts["examples"] + trend if row["flag"] is not None
    }
    body = "".join(
        f"<tr><td>{escape(d)}</td><td>{v['count']}</td><td>{v['baseline']}</td>"
        f"<td>{v['threshold']}</td><td>{'Spike' if v['flag'] else 'Within limit'}</td></tr>"
        for d, v in sorted(rows.items())
    )
    return f"""<h1>{title}</h1>
    <p>We checked {facts["eligible"]} of {facts["rows"]} days from {escape(facts["first"])} to {escape(facts["last"])}.
    The first seven days supply the initial baseline. They have no flag.</p>
    <section><h2>Daily ticket count</h2><figure aria-label="Ticket counts by date">
    <div class="plot">{"".join(bars)}</div>
    <figcaption><span>{escape(trend[0]["date"])}</span><span>{escape(trend[-1]["date"])}</span></figcaption></figure>
    <p>Last {len(trend)} days. Gray shows the initial history. Green marks days within the limit.
    Orange marks spikes.</p></section>
    <section><h2>Why a day qualifies</h2>
    <p>The count must exceed three times the median of the previous seven calendar days.
    The calculation excludes the current day. A count equal to the limit does not qualify.</p>
    <div class="scroll"><table><thead><tr><th>Date</th><th>Tickets</th><th>Median</th><th>Limit</th><th>Result</th></tr></thead>
    <tbody>{body}</tbody></table></div><p>Showing {len(rows)} of {facts["eligible"]} eligible days.
    Includes up to ten early alerts plus eligible days in the chart.</p></section>"""


def scalar_report(rule, facts):
    label = {
        "sum": "Sum",
        "mean": "Mean",
        "median": "Median",
        "min": "Minimum",
        "max": "Maximum",
        "count": "Nonblank count",
    }[rule["kind"]]
    sheet = f" on sheet {escape(rule['sheet'])}" if rule.get("sheet") else ""
    return f"""<h1>{escape(facts["value"])}</h1><p>{label} of <strong>{escape(rule["column"])}</strong>{sheet}.</p>
    <section><h2>Calculation</h2><p>The check used {facts["included"]} of {facts["rows"]} rows.
    It excluded {facts["rows"] - facts["included"]} blanks. No grouping or filters were applied.</p>
    <p>The validator recomputed the result from the original column.
    Whole results must match exactly. For fractions the relative tolerance is 10⁻¹².</p></section>"""


def render(result: dict) -> str:
    checks = result.get("checks", [])
    if not result.get("rule") or result["status"] not in {"completed", "failed"}:
        raise StorageError("A report requires a finished run with a calculation check")
    passed = (
        result["status"] == "completed" and checks and checks[-1]["verdict"] == "pass"
    )
    if passed:
        check = checks[-1]
        if (
            check["check_id"] != result["outputs"][0].get("check_id")
            or check["rule"] != result["rule"]
        ):
            raise StorageError("Report evidence does not match the run")
        facts = check["facts"]
        body = (
            spike_report(facts)
            if check["rule"]["kind"] == "spikes"
            else scalar_report(check["rule"], facts)
        )
    else:
        reason = result.get("error", "incomplete")
        body = f"<h1>Result withheld</h1><p>{escape(REASONS.get(reason, 'The analysis could not be verified.'))}</p><code>{escape(reason)}</code>"
    trail = []
    for i, c in enumerate(checks, 1):
        reason = c["reason"]
        note = (
            REASONS.get(reason, reason)
            if reason
            else "The independent calculation matched."
        )
        trail.append(
            f"<p><b>Check {i} · {escape(c['verdict'])}</b> &nbsp; {escape(note)}</p>"
            f'<details><summary>Evidence and file IDs</summary><div class="meta">'
            + "<br>".join(
                f"{key} &nbsp; {escape(str(c[key]))}"
                for key in (
                    "check_id",
                    "version",
                    "attempt_id",
                    "source_id",
                    "candidate_id",
                    "approved_id",
                )
            )
            + "</div></details>"
        )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
    <title>AnalystHarness · Calculation report</title><style>{STYLE}</style></head>
    <body><main><header><span>ANALYSTHARNESS &nbsp; / &nbsp; CALCULATION REPORT</span>
    <span class="{"pass" if passed else "warn"}">{"CHECK PASSED" if passed else "REVIEW REQUIRED"}</span></header>
    {body}<section><h2>Verification history</h2>{"".join(trail) or "No check completed."}</section>
    <footer>Run {escape(result["run_id"])}<span>Local report · Rule version 1</span></footer></main></body></html>"""
