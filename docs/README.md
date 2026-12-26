# How AnalystHarness works

You give the application a question and a file. Gemini selects the tools. Your computer checks the plan, runs each tool in Docker and saves the result.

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
4. [Phase 4 · Ask a question](05-agent.md) follows the request from PowerShell to Gemini, Docker and an Excel file.
5. [Phase 5 · Check the calculation](06-checks.md) shows why 30 fails a strict threshold and 31 passes. Follow a rejected script through a repair and open the HTML report.
6. [Phase 6A · Connect Gmail](07-gmail.md) sets up Desktop OAuth and checks for new inbox messages.
7. [Phase 6B · Approve senders](08-senders.md) controls which incoming messages can enter the request queue.
8. [Phase 6B · Save email requests](09-intake.md) extracts a question and stages CSV or Excel files for one pending run.
9. [Phase 6C · Analyze approved email](10-mail-analysis.md) reuses the saved run and verifies the nine-day ticket total.

[Phase 1 and 2 tests](03-tests.md) explain how we checked script execution. [Phase 3 tests](04-tools.md#6-what-did-we-test) cover the tools.

To try the example, follow the [setup and run instructions](../README.md).

## Where to change a behavior

| Responsibility | Start here |
|---|---|
| Decide which step runs next | [Graph wiring and routing](../src/analyst/graph/build.py) |
| Execute an analysis step | [Workflow nodes](../src/analyst/graph/nodes.py) |
| Start, pause or resume a run | [Checkpoint sessions](../src/analyst/graph/session.py) and [run ownership](../src/analyst/storage/runs.py) |
| Validate and stage a sandbox job | [Tool definitions](../src/analyst/tools/registry.py) and [staging](../src/analyst/sandbox/staging.py) |
| Execute the job and store its result | [Execution service](../src/analyst/sandbox/service.py) and [attempt records](../src/analyst/storage/attempts.py) |
| Decode the runner response | [Shared framing](../src/analyst/sandbox/protocol.py), [recipe results](../src/analyst/tools/results.py) and [check evidence](../src/analyst/checks/evidence.py) |
| Verify or export a file | [Artifact storage](../src/analyst/storage/artifacts.py) |
| Show a saved result | [Local previews](../src/analyst/reporting/results.py) and [HTML rendering](../src/analyst/reporting/render.py) |

## What comes next?

Phase 6D will add private replies in the original thread. See the [progress tracker](../progress.md).
