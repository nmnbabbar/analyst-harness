# Phase 10C · Interpreting the benchmark

28 December 2026 · [Latest measurements](../evaluations/results.md) · [Run the benchmark](23-benchmark.md)

R2 receives a script that incorrectly flags January 8 as a ticket spike. The checker rejects it. The second script uses a strict comparison, passes verification and exports the workbook. V2 receives the wrong comparison twice. Blocking the chart is the correct outcome.

Both cases should pass the benchmark. Only R2 completes after a repair. This distinction explains how four retry scenarios can produce two recoveries while satisfying all four expectations.

## How the report scores cases

The [runner](../tests/benchmark.py) records tool preparation events, model requests, elapsed time and verdicts. The [grader](../tests/benchmark_report.py) checks each case. The [metrics module](../tests/benchmark_metrics.py) compares the observations against fixed expectations and builds the summary after each case.

| Measure | Interpretation |
|---|---|
| Case pass rate | Share of evaluated cases meeting every assertion. Expected stops and blocked candidates can pass. |
| Tool selection | Exact ordered match for all prepared tool steps, including retries. P2 expects an empty list because code is disabled. File inspection is excluded. |
| Verification | Exact ordered verdict match on L2, R2, V1 and V2. An inconclusive result is required when V1 has a missing date. A missing sequence fails the comparison. |
| Repair completion | Fraction of cases with a second script request that end completed without an error. R1 retains an unchecked candidate. R2 produces an approved table. |
| Mean latency | Arithmetic mean of recorded case times, including expected stops. Automated clarification contributes no human wait time. |
| p95 latency | Sort durations and take the one-based rank `ceil(0.95 × n)`. With 14 cases that selects the maximum. |
| Model usage | Count simulated plan and code requests. Report total, mean and fraction of measured cases with zero requests. No token count is inferred. |

A metric with no eligible cases displays `N/A`. A subset run covers only the selected cases. The fixed responses deliberately control which scripts fail. These figures measure workflow behavior under those conditions. Report live Gemini accuracy and provider latency separately.

## Check the calculations

Run `uv run --locked python -m pytest tests/test_benchmark_metrics.py -q` for the [metric tests](../tests/test_benchmark_metrics.py). They cover missing measurements, incorrect step order, missing verdicts, expected failures, percentile boundaries and report output. Each batch retains its observations in `var/evaluations/<batch>/results.json`.
