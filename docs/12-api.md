# Phase 6E · Web API and unified history

26 December 2026 · [Start the server](../README.md#run-locally) · [Interactive API](http://127.0.0.1:8000/docs)

**Input** — [tickets.csv](../examples/tickets.csv) and a request to sum `count`. **Expected output** — 131 across nine rows, with independent evidence when you request a sum check.

## Follow one request

[main.py](../src/analyst/api/main.py) constructs the app. During startup it loads settings, resolves an operator token, migrates SQLite and starts [the runtime](../src/analyst/workers/runtime.py). The [Gmail service](19-architecture.md) independently starts its own worker. Both processes use the same analysis library and storage.

1. [Conversations](../src/analyst/api/conversations.py) create a web conversation. Upload a file as multipart field `file`. [File validation](../src/analyst/contracts/files.py) checks names, type and contents for both channels. The web upload gets an opaque ID under `uploads/`.
2. [Request submission](../src/analyst/services/requests.py) checks conversation ownership, selected IDs, byte limits and hashes. It copies the selected inputs into a new run. Gmail instead checks the approved sender, message ID and mailbox before registering the same kind of job. Both paths commit the snapshots' metadata, message, job and initial event together.
3. The HTTP response returns `202 Accepted` with `conversation_id`, `run_id` and `status`. [The worker](../src/analyst/workers/analysis.py) atomically claims the next queued job. [Analysis](../src/analyst/services/analysis.py) constructs the graph input from the stored question and file IDs. Only web jobs can opt in to generated code. The model receives no host paths.
4. [Graph nodes](../src/analyst/graph/build.py) record progress using fixed names. Checkpoint state remains in `checkpoints.sqlite`. If a clarification is needed, read `question` from the result and post an answer in the same conversation. A second answer or changed permissions are rejected.
5. [Results](../src/analyst/api/analyses.py) read saved checkpoints without another model call. A download must be an output of a completed run and a verified artifact. The server rechecks its bytes. The HTML report requires an explicit calculation check.
6. [Gmail](../src/analyst/services/mail.py) uses the original private recipient, thread and existing outbox. Delivery requires separate consent and settings. Replaying history or opening results never sends mail.

## API reference

All paths below are relative to `/api/v1`. Direct API clients use `Authorization: Bearer <token>` on each request. Gmail history is read-only for both authentication methods. The [browser workspace](17-development.md) uses an HTTP-only session cookie. The [OpenAPI document](http://127.0.0.1:8000/openapi.json) describes the request and response schemas.

| Method and route | Purpose |
|---|---|
| `POST /auth/login`, `GET /auth/me`, `POST /auth/logout` | Sign in with a JSON token field from React, check the session or sign out. |
| `POST /conversations`, `GET /conversations` | Create a web conversation or list both channels |
| `GET /conversations/recent` | Return up to 20 web chats ordered by last message, with the first 100 characters of each opening question |
| `POST /conversations/search` | Search both channels by message content. Pass optional `text`, `channel` and `before` fields. See [pagination](16-history.md). |
| `GET /conversations/{cid}` | Read the ordered messages, run states, parent IDs and file versions |
| `POST /conversations/{cid}/attachments`, `GET /conversations/{cid}/attachments` | Upload a web file or list attachments. Gmail inputs are read-only. |
| `POST /conversations/{cid}/messages` | Queue a question or answer an outstanding clarification |
| `GET /analyses`, `GET /analyses/{run}` | List runs or inspect status and a safe error code |
| `GET /analyses/{run}/events` | Replay and follow server-sent events until the run pauses or stops |
| `GET /analyses/{run}/results` | Read the question, plans, verified previews and output IDs as applicable |
| `GET /analyses/{run}/evidence`, `GET /analyses/{run}/report` | Read check records or render checked HTML |
| `GET /artifacts/{artifact}/download` | Fetch a verified output as a file |

### Request bodies

Use the [ticket request](../README.md#try-the-ticket-example) for a new run. For a run in `waiting`, post just the answer and run ID to its conversation.

~~~json
{"text": "Use the count column.", "answer_to": "<waiting run UUID>"}
~~~

For a follow-up, pass `parent_run_id` from a completed analysis in this conversation. Omit `attachment_ids` to reuse its input set. New questions without a parent require attachments. Each new question creates a distinct run, so check history before repeating a submission after a network timeout. See [Phase 6F](13-followups.md) for Gmail thread matching and version choices.

### Progress and failure handling

Use authenticated streaming `fetch` to read `text/event-stream`. Reconnect with the last received numeric `Last-Event-ID` header to get later events. A resumed analysis uses the same run ID. Events contain IDs, timestamps and names such as `analysis.queued`, `inspect.started` and `analysis.completed`. Fetch results separately.

Supply a content length for uploads and other writes. `401` means authentication is required, `404` indicates an unknown or inaccessible resource, `409` signals a conflicting state, `413` means the request is too large, `422` indicates invalid input and `503` indicates missing model configuration. Check the run's `status` if the worker reports an error.

[Migration 010](../src/analyst/storage/migrations/010_application.sql) imports existing Gmail runs without queuing work or scheduling mail. Unstarted jobs survive a restart. When a five-minute lease expires, the worker requeues a claim that never started graph work, recognizes finished runs and marks uncertain execution `interrupted` for review. The graph deadline is three minutes. [Phase 6G](14-recovery.md) also resumes safe checkpoints, cleans tracked containers and verifies uncertain replies. Automatic delivery retains an existing opt-in under a lease until the attempt returns.

## Verification

[HTTP tests](../tests/test_api.py) cover authorization, isolation, restart, stale claims, migration, attachment integrity, event replay and revocation. [Docker checks](../tests/test_docker_checks.py) submit the spike example through FastAPI, run the graph with deterministic model responses and verify a real workbook and report. See [progress](../progress.md) for measured results.
