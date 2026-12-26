# Phase 6C · Analyze approved email

26 December 2026

The approved sender asked “How many tickets did we receive in nine days?” and attached [tickets.csv](../examples/tickets.csv). The expected total is **131**. Seven days at ten tickets each contribute 70. The final two days add 30 and 31.

## Choose how to run

Complete [Gmail intake](09-intake.md), configure Gemini and start Docker Desktop with the [runner image](../README.md#run-the-sandbox). Use one worker.

| Command after `uv run --locked analyst` | Action |
|---|---|
| `gmail sync` | Discover messages and check sender eligibility. |
| `gmail ingest` | Sync and stage questions and original files. |
| `gmail analyze` | Analyze up to 20 ready requests from local storage. No Gmail connection is needed. |
| `gmail process` | Sync, stage and analyze in sequence, including earlier ready requests. |
| `gmail process --watch` | Repeat the sequence in the foreground. Wait 60 seconds between successful passes. Stop with Ctrl+C. |

The analysis commands can use Gemini quota. Their output shows run IDs, statuses, call counts and any check verdicts. View previews separately with `analyst status`. No command sends a reply.

## Reproduce the checked ticket run

For an independent check, stage the email first. Keep the automatic worker stopped so it does not claim the run before you choose the rule. This example assumes exactly one new request.

~~~powershell
$batch = uv run --locked analyst gmail ingest | ConvertFrom-Json
if ($batch.ready.Count -ne 1) { throw 'Select one ready run ID for this check' }
$id = $batch.ready[0]
uv run --locked analyst gmail analyze --run-id $id --check sum --column count
uv run --locked analyst status $id --report "var/$id.html"
~~~

The [operator selects the rule](../src/analyst/graph/commands.py). The validator independently recomputes the sum from the original attachment. The live test used all nine rows, passed the check and saved an HTML report. Repeating the analyze command returned an empty list.

The automatic worker uses ordinary built-in tool checks. Independent calculation checks require one selected run and one original table. Choose sum, count, mean, minimum or maximum. Use `--sheet` when needed. Email cannot enable generated Python or SQL.

## Follow one execution

1. [Dispatch](../src/analyst/gmail/analysis.py) selects approved requests for the configured mailbox. It reads the existing question and maps the saved input IDs to `data0`, `data1` and subsequent aliases. The [migration](../src/analyst/storage/migrations/008_mail_analysis.sql) prevents new CSV or XLSX inputs from being appended to an email run.
2. [Run ownership](../src/analyst/storage/runs.py) checks current sender approval and claims the run under one SQLite write lock. The same run ID identifies the [LangGraph checkpoint](../src/analyst/graph/session.py). Completed, failed, busy and waiting runs are excluded from automatic dispatch.
3. [Inspection](../src/analyst/graph/nodes.py) verifies each file and reads its schema in Docker. Gemini gets the extracted question, file schema, supported tools and limited planning context. The worker excludes raw email, sender records, attachment bytes and row previews from the planning request. Remote tracing is disabled for email analysis.
4. Docker executes the selected built-ins. [Saved results](../src/analyst/reporting/results.py) remain local. Revocation during a run cannot undo a model request already made. It marks the request cancelled and prevents normal completion.

If the graph reports `waiting`, inspect the question with `analyst status` and use the existing local `analyst resume` command. Revoking approval prevents resume. Email clarifications and replies are still pending. A forced stop during execution can leave a busy run. Automatic recovery of those runs is a later milestone.

## Test evidence

[Dispatch tests](../tests/test_mail_analysis.py) exercise real SQLite and LangGraph with fixed model and Docker responses. The [Docker integration test](../tests/test_docker_checks.py) checks the sum using real containers and a fixed plan. [Progress](../progress.md) records the separate live Gemini test.
