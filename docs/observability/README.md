# Observability and trace architecture

[Project](../../README.md) · [Engineering guides](../README.md) · [Service architecture](../19-architecture.md)

Select **View Trace** in a web or Gmail conversation. The page at `/trace/{run_id}` shows the steps that ran. Select a step to inspect its evidence. The local trace needs no LangSmith key or extra model call.

## Follow one analysis

The [Docker demo](../20-agent-demo.md) uses [tickets.csv](../../examples/tickets.csv) and [fixed model replies](../../examples/phase5.py). The request is to flag days when the count exceeds three times the median of the previous seven days. Export the checked table to Excel.

1. **Receive.** FastAPI queues the request and returns a `run_id`. The web worker claims the job.
2. **Inspect and plan.** Docker reads the file structure. No local rule matches the request. The model proposes `run_python` followed by `export_excel`. The agent validates the plan.
3. **Execute.** The first script runs successfully. It uses `>=` and flags January 8. The count of 30 equals the limit.
4. **Verify.** A separate container checks the candidate table against the original CSV. The check rejects the flags. The system withholds the table.
5. **Repair.** The agent keeps the plan. It sends the task, schema and error code to the model. The replacement script uses `>`. Only January 9 qualifies, with 31 tickets.
6. **Deliver.** The second check passes. The export tool reads the approved table. The worker records `analysis.completed`.

The demo uses three model calls for planning, code generation and repair. A live model can succeed on the first attempt. For a zero-call example, attach the same CSV and ask “Plot count by date as a line chart.”

## Architecture

```mermaid
flowchart TD
    W[FastAPI web worker] --> G[Shared LangGraph workflow]
    M[Independent Gmail worker] --> G
    G --> O[Node and routing observers]
    O --> E[(app.sqlite · events)]
    G --> C[(checkpoints.sqlite · graph state)]
    G --> D[Docker execution and verification]
    D --> A[(app.sqlite · attempts and checks)]
    D --> F[artifacts/ · scripts and files]
    E --> S[FastAPI event stream]
    A --> R[FastAPI read-only endpoints]
    C --> R
    F --> R
    S --> T[React timeline]
    T --> I[Step inspector]
    R --> I
```

Both workers use the same local storage. Gmail can process a job while FastAPI is offline. FastAPI must run to display the saved trace.

## 1. Find the records

| Default location | What to look for |
|---|---|
| `var/app.sqlite` | `jobs` and `messages` identify the request. `events` records transitions. `model_calls` records dispatches. `gmail_replies` records delivery status. |
| `var/app.sqlite` | `attempts` links scripts to inputs and outputs. `checks` links a candidate to its verdict and approved table. `artifacts` stores file metadata and checksums. |
| `var/checkpoints.sqlite` | [LangGraph checkpoints](../../src/analyst/graph/session.py) contain file profiles, accepted plan revisions, validation errors and completed steps. |
| `var/artifacts/` | Files named by artifact ID include the CSV, both scripts, candidate tables, approved table and workbook. |

## 2. Capture a step

[build.py](../../src/analyst/graph/build.py) wraps the graph nodes with [observers](../../src/analyst/graph/progress.py). `observed_route()` records the selected path and reason. `observed()` reports the start, calls the node, measures its duration with a monotonic clock and reports the outcome. It returns the original state update.

The [analysis service](../../src/analyst/services/analysis.py) checks that the job is running. Its `notify()` callback calls [`event()`](../../src/analyst/services/requests.py) to insert a row. The [worker](../../src/analyst/workers/analysis.py) records job start and completion separately.

## 3. Connect events to evidence

One recorded demo produced these events. Both checks ended with `check.ready`. The reason and retry flag distinguish the outcomes.

| Event ID | Event | Attempt prefix | Rule or reason | Retry | Duration |
|---|---|---|---|---|---|
| 12 | `check.started` | `2ee2ff` | `spikes` | 0 | — |
| 13 | `check.ready` | — | `flag_mismatch` | 1 | 2,078 ms |
| 18 | `check.started` | `890231` | `spikes` | 0 | — |
| 19 | `check.ready` | — | — | 0 | 2,172 ms |

Both attempts used plan revision 0 and step 0. The `attempt_id` identifies which execution passed. Follow `attempts.code_id` to the script and `checks.attempt_id` to the [verification record](../../src/analyst/checks/records.py).

Run this read-only query in `var/app.sqlite`. Bind `:run_id` to the full ID from the page URL.

```sql
SELECT id, event, tool, rule, reason, retry, duration_ms,
       revision, step_index, attempt_id
FROM events
WHERE run_id = :run_id
ORDER BY id;
```

## 4. Retrieve the trace

[FastAPI](../../src/analyst/api/analyses.py) requires the operator session or bearer token. Each route below starts with `GET /api/v1/analyses/{run}`.

| Suffix | Response |
|---|---|
| `/events` | Saved events followed by live updates through Server-Sent Events (SSE) |
| `/trace` | Request, file profiles, permissions, plans, attempts, checks and reply status |
| `/trace/scripts/{attempt}` | Python or SQL source and an available comparison |
| `/results` and `/evidence` | Saved outputs and independent check records |

FastAPI polls SQLite every 250 ms while a job is active. The [browser client](../../frontend/src/api.ts) sends `Last-Event-ID` on reconnect. The server returns newer events in ID order. Reading the trace never resumes the job or sends mail.

## 5. Read the story in React

[Progress.tsx](../../frontend/src/Progress.tsx) receives events. [trace.ts](../../frontend/src/trace.ts) pairs each start with its outcome. [RunTrace.tsx](../../frontend/src/RunTrace.tsx) displays events 12 and 13 as **Verify calculation · Rejected**.

Select **Repair Python**. The [inspector](../../frontend/src/TraceInspector.tsx) requests the script by attempt ID. The [trace service](../../src/analyst/services/trace_view.py) checks access, file type and integrity. It compares scripts with the same language and inputs after a failure or rejection. The [code viewer](../../frontend/src/TraceCode.tsx) highlights the change.

```diff
- table['flag'] = (table['count'] >= table['threshold']).astype('boolean')
+ table['flag'] = (table['count'] > table['threshold']).astype('boolean')
```

Use **Next step** to inspect the passing check. Select **Analysis complete** to see the workbook. Follow its execution link to the export step. **Follow live** resumes automatic selection. Refresh to reopen a selected step. **Back to conversation** returns to the workspace.

## Logs, privacy and limits

- [Application logs](../../src/analyst/logging_config.py) go to standard error. Set `ANALYST_LOG_FORMAT=json` for UTC timestamps and full IDs. Set `ANALYST_LOG_LEVEL=DEBUG` for more detail. Restart after changing settings.
- [LangSmith export](../../src/analyst/graph/tracing.py) is optional for web runs. Set `LANGSMITH_TRACING=false` to disable it. Keep `ANALYST_TRACE_CONTENT=false` to hide model inputs and outputs. Gmail runs disable remote tracing.
- Events exclude prompts, raw exceptions, scripts and rows. The authenticated inspector can show questions, plans, source and approved previews. Use synthetic data for demonstrations.
- Elapsed time includes waits. Node times include orchestration. Attempt times measure a narrower operation. Docker limits describe the current configuration. The model count includes dispatch records written before provider calls. It cannot establish token use or billing.
- [Migration 014](../../src/analyst/storage/migrations/014_trace.sql) added timing and diagnostic fields. [Migration 015](../../src/analyst/storage/migrations/015_trace_links.sql) added execution links. Restart the API and any active Gmail worker after updating. For older runs, use **Saved scripts** if a step lacks an exact link.
- Gmail delivery can occur after analysis completion. Check the [delivery worker](../../src/analyst/gmail/runtime.py) and reply status separately. The timeline assumes sequential graph nodes. Parallel branches would need explicit start and end identifiers.

## Tests

[API and access](../../tests/test_api.py) · [Docker repair and comparison](../../tests/test_docker_checks.py) · [Gmail delivery](../../tests/test_replies.py) · [Browser interactions](../../frontend/src/trace.test.tsx) · [Logging](../../tests/test_logging.py)
