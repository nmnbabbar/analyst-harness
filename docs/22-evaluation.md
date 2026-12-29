# Phase 10A · Evaluation cases and results

28 December 2026 · [Guide](README.md) · [Case definitions](../evaluations/cases.json)

Start with [tickets.csv](../examples/tickets.csv). Seven days at 10 tickets plus 30 and 31 give **131 tickets**. The spike threshold is three times the preceding seven-day median, or 30 on both eligible days. January 8 equals that threshold. Only January 9 exceeds it.

## Results

**12 tests passed in 109.28 seconds across 14 scenarios.** Five unrelated tests were deselected. Ten selected tests used real Docker. P2 and G2 used simulated execution. All model replies and Gmail transport were simulated where used. No email was sent.

| Case | Observed outcome | Result | Pytest call time |
|---|---|---|---:|
| L1 | Ticket chart exported as PNG with zero model calls | Pass | 15.17 s with C1 |
| L2 | Independent sum check passed at 131 with zero calls | Pass | 15.47 s with L3 |
| L3 | Group totals A = 3 and B = 3 with XLSX output and zero calls | Pass | Included in L2 |
| P1 | Unchecked median stayed hidden as a candidate after two calls | Pass | 5.83 s |
| P2 | Disabled Python blocked the entire plan after inspection | Pass | 1.06 s |
| P3 | Two execution failures stopped the run with no outputs | Pass | 6.73 s |
| C1 | Missing columns prompted clarification, then paid by invoice_id produced PNG | Pass | Included in L1 |
| C2 | Clarifying count produced a workbook with 131 in its preview | Pass | 9.59 s |
| R1 | One script retry recovered without replanning in three calls | Pass | 7.31 s |
| R2 | Rejected the extra alert, repaired the script and exported the January 9 result | Pass | 16.14 s |
| V1 | Missing January 9 made the check inconclusive and blocked output | Pass | 7.95 s |
| V2 | Two incorrect scripts were rejected and no chart was created | Pass | 12.51 s |
| G1 | Standalone Gmail worker summed 10 and 31 to 41 with zero calls | Pass | 8.37 s |
| G2 | One simulated threaded reply and read-only history both showed 131 | Pass | 1.63 s |

Times cover test bodies, including assertions. Two tests each exercise two scenarios. These timings cannot establish individual request latency or live model accuracy. The first attempt failed during pytest temporary directory setup. The reported run used a fresh directory.

## How to interpret a pass

Each [case](../evaluations/cases.json) specifies a prompt, source file or inline CSV, code permission, expected behavior and a pytest reference. Apply the date replacement in V1 before uploading. Supply an answer only after a clarification. The scenario field describes controlled model behavior or test setup. Keep it out of the user prompt.

For R2 the [fixed model](../examples/phase5.py) first uses `>=`. The [test](../tests/test_docker_checks.py) inspects both verdicts, compares the scripts in the trace, checks the approved artifact ID and opens the workbook. A rejection alone would fail R2. In V2 a second rejection must stop execution before the chart is created.

The [workflow tests](../tests/test_docker_graph.py) check PNG signatures and workbook previews. They do not grade chart appearance. P1 and R1 check how the system handles unverified scripts. Neither asserts the numerical median. P2 uses a [simulated sandbox](../tests/test_graph.py). G2 uses a [simulated reply and calculation](../tests/test_replies.py), so its score concerns delivery and history.

## Repeat the checks

Run from the project root with Docker Desktop in Linux mode. The selector uses the test references in the dataset. The tests provide their own inputs, so editing a prompt in JSON alone will not change the executed request.

~~~powershell
docker build --tag analyst-sandbox:phase5 ./runner
if ($LASTEXITCODE) { throw "Runner build failed" }
$cases = Get-Content evaluations/cases.json -Raw -Encoding UTF8 | ConvertFrom-Json
$nodes = $cases.test | Sort-Object -Unique
$testRoot = Join-Path $env:TEMP ("analyst-eval-" + [guid]::NewGuid())
$previous = $env:ANALYST_TEST_DOCKER
try {
    $env:ANALYST_TEST_DOCKER = "1"
    uv run --locked --with-requirements runner/requirements.txt python -m pytest -q `
        -p no:cacheprovider --basetemp $testRoot --tb=short --durations=15 @nodes
} finally {
    $env:ANALYST_TEST_DOCKER = $previous
}
~~~

## Next measurement

Phase 10B will submit the case inputs directly and retain individual run IDs and trace links. Phase 10C will report tool accuracy, calls, available token usage, latency and recovery. Keep live results separate in Phase 10D. A live model may solve the spike case on its first attempt. Count that as task success and exclude it from the repair denominator.
