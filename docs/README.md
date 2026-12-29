# How AnalystHarness works

You give the application a question and a file. The [local planner](18-errors.md) handles the starter prompts. Gemini plans other requests. Your computer checks the plan, runs each tool in Docker and saves the result.

## Is this a mock?

**We ran the ticket example with a real Gemini request and Docker.** Automated tests also use fixed replies so we can reproduce errors without using API quota.

## Follow the ticket example

We want to know how many support tickets we received in nine days. The [CSV file](../examples/tickets.csv) contains one row per day.

| Days | Tickets per day | Total |
|---|---:|---:|
| 1 to 7 | 10 | 70 |
| 8 | 30 | 30 |
| 9 | 31 | 31 |
| **All nine days** | | **131** |

We chose a small file so we could check the answer by hand.

1. [Phase 1 · Save the input](01-foundation.md) explains how the application keeps a copy of the CSV file.
2. [Phase 2 · Run a script](02-sandbox.md) follows that copy into Docker and shows where the result goes.
3. [Phase 3 · Use a tool](04-tools.md) shows how to calculate the total, export it to Excel and create a chart.
4. [Phase 4 · Ask a question](05-agent.md) follows the request from the API to Gemini, Docker and an Excel file.
5. [Phase 5 · Check the calculation](06-checks.md) shows why 30 fails a strict threshold and 31 passes. Follow a rejected script through a repair and open the HTML report.
6. [Phase 6A · Connect Gmail](07-gmail.md) sets up Desktop OAuth and checks for new inbox messages.
7. [Phase 6B · Approve senders](08-senders.md) controls which incoming messages can enter the request queue.
8. [Phase 6B · Save email requests](09-intake.md) extracts a question and stages CSV or Excel files for one pending run.
9. [Phase 6C · Analyze approved email](10-mail-analysis.md) reuses the saved run and verifies the nine-day ticket total.
10. [Phase 6D · Reply privately](11-replies.md) returns the verified answer in the original thread and checks the Sent copy.
11. [Phase 6E · FastAPI and shared workers](12-api.md) covers web uploads, queueing, progress, downloads and read-only Gmail history.
12. [Phase 6F · Follow-ups](13-followups.md) shows how a corrected file updates a total and chart while retaining the original results.
13. [Phase 6G · Recovery](14-recovery.md) follows interrupted graph steps, abandoned containers and uncertain Gmail delivery.

[Phase 1 and 2 tests](03-tests.md) explain how we checked script execution. [Phase 3 tests](04-tools.md#6-what-did-we-test) cover the tools.

To try the example, follow the [setup and run instructions](../README.md).

## Where to change a behavior

| Responsibility | Start here |
|---|---|
| Route HTTP requests and start the workers | [FastAPI application](../src/analyst/api/main.py), [routers](../src/analyst/api/) and [runtime](../src/analyst/workers/runtime.py) |
| Create and execute jobs | [Request service](../src/analyst/services/requests.py) and [analysis service](../src/analyst/services/analysis.py) |
| Decide which step runs next | [Graph wiring and routing](../src/analyst/graph/build.py) |
| Execute an analysis step | [Workflow nodes](../src/analyst/graph/nodes.py) |
| Start, pause or resume a run | [Checkpoint sessions](../src/analyst/graph/session.py) and [run ownership](../src/analyst/storage/runs.py) |
| Validate and stage a sandbox job | [Tool definitions](../src/analyst/tools/registry.py) and [staging](../src/analyst/sandbox/staging.py) |
| Execute the job and store its result | [Execution service](../src/analyst/sandbox/service.py) and [attempt records](../src/analyst/storage/attempts.py) |
| Decode the runner response | [Shared framing](../src/analyst/sandbox/protocol.py), [recipe results](../src/analyst/tools/results.py) and [check evidence](../src/analyst/checks/evidence.py) |
| Verify or export a file | [Artifact storage](../src/analyst/storage/artifacts.py) |
| Show a saved result | [Local previews](../src/analyst/reporting/results.py) and [HTML rendering](../src/analyst/reporting/render.py) |

## What comes next?

[Phase 10B](23-benchmark.md) runs each case independently and saves [measured results and trace links](../evaluations/results.md). [Phase 10C](24-metrics.md) explains the aggregate scores. [Phase 10D](25-basic-scope.md) covers basic calculations, unsupported requests and separate live results.

[Phase 9B](observability/README.md) shows how to inspect a live or saved run, compare generated scripts and follow an output back to its execution. [Phase 10A](22-evaluation.md) records the 14 evaluation cases and their controlled test results.

[Phases 7A and 7B](15-workspace.md) add the conversational workspace and verified results. [Phase 7C](16-history.md) adds unified history, file versions and side-by-side comparison. [Phase 7D](17-development.md) covers startup and local sessions. [Phase 7F](19-architecture.md) explains service boundaries, the Gmail CLI and scaling decisions. [Phase 8](20-agent-demo.md) covers local routing, script repair and Gmail delivery. See the [progress tracker](../progress.md).
