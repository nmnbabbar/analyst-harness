# Phase 6C · Analyze approved email

26 December 2026

The approved sender asked “How many tickets did we receive in nine days?” and attached [tickets.csv](../examples/tickets.csv). The expected total is **131**. Seven days at ten tickets each contribute 70. The final two days add 30 and 31.

## Choose how to run

Start the [Gmail worker](19-architecture.md#gmail-commands) with Docker running, a configured Gemini key and an approved sender.

| Poll mode | Action |
|---|---|
| `uv run python -m analyst.gmail.main poll sync` | Discover new mail and record eligible IDs |
| `uv run python -m analyst.gmail.main poll stage` | Also validate and save attachments for explicit review |
| `uv run python -m analyst.gmail.main poll queue` | Queue newly accepted requests for the worker |

## Reproduce the checked ticket run

Stage the message. Select its ID from `ready`. Run `uv run python -m analyst.gmail.main start RUN_ID --check sum --column count`. To inspect the saved job through the optional web API, use `GET /api/v1/analyses/{run}`, then read `/results`, `/evidence` or `/report` under that run.

The [operator selects the rule](../src/analyst/gmail/main.py). The validator independently recomputes the sum from the original attachment. The live test used all nine rows, passed the check and saved an HTML report. A second start request for the same run is rejected.

The automatic worker uses ordinary built-in tool checks. Independent calculation checks require one selected run and one original table. Choose sum, count, mean, minimum or maximum. Use `--sheet` when needed. Email cannot enable generated Python or SQL.

## Follow one execution

1. [Dispatch](../src/analyst/services/analysis.py) selects approved requests for the configured mailbox. It reads the existing question and maps the saved input IDs to `data0`, `data1` and subsequent aliases. The [migration](../src/analyst/storage/migrations/008_mail_analysis.sql) prevents new CSV or XLSX inputs from being appended to an email run.
2. [Run ownership](../src/analyst/storage/runs.py) checks current sender approval and claims the run under one SQLite write lock. The same run ID identifies the [LangGraph checkpoint](../src/analyst/graph/session.py). Completed, failed, busy and waiting runs are excluded from automatic dispatch.
3. [Inspection](../src/analyst/graph/nodes.py) verifies each file and reads its schema in Docker. Gemini gets the extracted question, file schema, supported tools and limited planning context. The worker excludes raw email, sender records, attachment bytes and row previews from the planning request. Remote tracing is disabled for email analysis.
4. Docker executes the selected built-ins. [Saved results](../src/analyst/reporting/results.py) remain local. Revocation during a run cannot undo a model request already made. It marks the request cancelled and prevents normal completion.

If the graph reports `waiting`, inspect the question and [post a clarification](12-api.md#request-bodies). Revoking approval prevents resume. An approved sender can also [reply in the same thread](13-followups.md#gmail-replies).

## Test evidence

[Dispatch tests](../tests/test_mail_analysis.py) exercise real SQLite and LangGraph with fixed model and Docker responses. The [Docker integration test](../tests/test_docker_checks.py) checks the sum using real containers and a fixed plan. [Progress](../progress.md) records the separate live Gemini test.
