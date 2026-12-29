# Phase 10B · Run and inspect the benchmark

28 December 2026 · [Latest results](../evaluations/results.md) · [Case definitions](../evaluations/cases.json)

Case R2 starts with nine days of tickets. Expect a rejected script, a corrected script and one approved alert on January 9. Open R2 in the report to compare the two scripts.

## Run the cases

Use PowerShell at the repository root with Docker Desktop in Linux mode.

~~~powershell
docker build --tag analyst-sandbox:phase5 ./runner
uv run --locked python -m pytest tests/benchmark.py -q -p no:cacheprovider --tb=short
uv run --locked python scripts/replay_benchmark.py --check
~~~

The [runner](../tests/benchmark.py) reads the dataset directly. It creates one request per case, applies any date substitution, passes the code permission and check, and resumes a waiting run with the supplied answer. The [controlled providers](../tests/benchmark_providers.py) use case IDs to select fixed replies and synthetic Gmail messages. Docker executes real tools and scripts. G1 starts the Gmail worker in a separate process with polling and sending disabled. G2 intercepts the mail session in memory and checks one threaded reply.

The [grader](../tests/benchmark_report.py) checks the expected behavior and records the outcome after each case. The JSON descriptions explain the expectations. When adding a case, also add its executable assertions and any simulated responses. The Phase 10A test references remain available for comparison.

## Inspect the traces

Use the [replay script](../scripts/replay_benchmark.py) in place of the usual FastAPI process on port 8000. Run Vite in a second terminal if it is not already running.

~~~powershell
uv run --locked python scripts/replay_benchmark.py
~~~

~~~powershell
npm.cmd --prefix frontend run dev
~~~

Open a trace link in the [report](../evaluations/results.md) and use the [local operator sign-in](17-development.md). Replay starts the API with workers disabled. The links require the matching local database. Each batch keeps its own SQLite files, artifacts, JSON measurements and Markdown report under `var/evaluations/<batch>`. Pass a batch ID to the replay script to open an earlier run. The latest report changes even when you select a subset with pytest.

## Read the numbers

- A pass means the case satisfied its assertions. P2, P3, V1 and V2 require blocked outputs. P1 and R1 test candidate handling without grading the numerical median.
- Seconds measure wall time from input preparation through the workflow response, including automated clarifications and Gmail process or delivery checks. Trace reads and grading follow the timer.
- Each tool entry comes from a preparation event. Repeated entries show retries. Initial file inspection is outside this list.
- The call count measures simulated requests. Model accuracy, provider latency and token usage remain unmeasured. [Phase 10C](24-metrics.md) explains the aggregate metrics. Phase 10D will evaluate live integrations.
