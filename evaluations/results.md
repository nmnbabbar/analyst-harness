# Phase 10C · Controlled benchmark

**14 of 14 evaluated cases passed.** Batch `20261228T120421Z-910c6b` uses real Docker, fixed model responses and simulated Gmail.

## Aggregate results

| Metric | Result |
|---|---:|
| Cases meeting all expectations | 14/14 (100.0%) |
| Tool selection accuracy, exact sequence | 14/14 (100.0%) |
| Verification verdicts matching expectations | 4/4 (100.0%) |
| Workflows completed after a script repair | 2/4 (50.0%) |
| Mean case latency | 7.698 s |
| p95 case latency, nearest rank | 13.844 s |
| Simulated model calls | 20 total, 1.43 per case |
| Cases using zero model calls | 5/14 (35.7%) |
| Token usage | Unavailable |

Timing covers 14 cases and model counts cover 14. Times include setup, automatic clarification and mail handling. With fewer than 20 observations, nearest-rank p95 equals the slowest case.

A safe stop can pass. P3 and V2 deliberately repeat the fault after a retry. R1 and R2 receive corrected code. Verification compares the full verdict sequence for each checked case. Tool sequences include retries and required blocks. Fixed replies limit what these scores tell us about live model performance.

## Individual results

| Case | Grade | Workflow outcome | Seconds | Calls | Tool steps | Checks | Trace |
|---|---|---|---:|---:|---|---|---|
| L1 | Pass | completed | 9.500 | 0 | chart | — | [332385d2](http://127.0.0.1:5173/trace/332385d2-4944-4d42-b94a-59e70a8e60dc) |
| L2 | Pass | completed | 8.359 | 0 | aggregate | pass | [0b5b1368](http://127.0.0.1:5173/trace/0b5b1368-cd1f-47ca-a335-d6594be999f7) |
| L3 | Pass | completed | 7.937 | 0 | aggregate → export_excel | — | [cbafa242](http://127.0.0.1:5173/trace/cbafa242-9ee3-4753-9b6d-10d829ade600) |
| P1 | Pass | completed | 7.312 | 2 | run_python | — | [125b3725](http://127.0.0.1:5173/trace/125b3725-b9f6-43f2-9983-8ce35fa51ea5) |
| P2 | Pass | policy_denied | 3.703 | 1 | — | — | [15e0e2b0](http://127.0.0.1:5173/trace/15e0e2b0-2927-4fc9-9673-7be3acb09b0b) |
| P3 | Pass | execution_error | 6.437 | 3 | run_python → run_python | — | [dd332220](http://127.0.0.1:5173/trace/dd332220-c452-4760-9852-675a957b7725) |
| C1 | Pass | completed | 6.500 | 0 | chart | — | [7da920d3](http://127.0.0.1:5173/trace/7da920d3-8c6b-42c7-8ff6-ce320b4000aa) |
| C2 | Pass | completed | 7.375 | 2 | aggregate → export_excel | — | [95079ae0](http://127.0.0.1:5173/trace/95079ae0-549f-4693-9d00-c42a19bdfa1a) |
| R1 | Pass | completed | 6.922 | 3 | run_python → run_python | — | [62ad0b70](http://127.0.0.1:5173/trace/62ad0b70-d176-4160-981e-7d9fa4e48d1a) |
| R2 | Pass | completed | 13.844 | 3 | run_python → run_python → export_excel | reject → pass | [3c07e977](http://127.0.0.1:5173/trace/3c07e977-994f-4911-82d0-6aed8e8f3e0c) |
| V1 | Pass | date_coverage | 7.094 | 2 | run_python | inconclusive | [a5a2d2db](http://127.0.0.1:5173/trace/a5a2d2db-6894-488a-bc4a-f4f1dbd5549e) |
| V2 | Pass | flag_mismatch | 11.204 | 3 | run_python → run_python | reject → reject | [a068fcbb](http://127.0.0.1:5173/trace/a068fcbb-329e-4fd8-8d31-73e87d6d9475) |
| G1 | Pass | completed | 6.812 | 0 | aggregate | — | [de5ee0af](http://127.0.0.1:5173/trace/de5ee0af-80a0-44fb-968a-e86ad2225f34) |
| G2 | Pass | completed | 4.766 | 1 | aggregate | — | [341a9966](http://127.0.0.1:5173/trace/341a9966-b2b8-43f0-b00b-824ccb37568e) |

Open the local Trace Explorer with the API pointed at `var/evaluations/20261228T120421Z-910c6b`. See the [replay guide](../docs/23-benchmark.md).
