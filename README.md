# AnalystHarness

Ask a question about attached CSV or XLSX files through a local FastAPI service or an approved Gmail account. Both channels use the same SQLite queue, LangGraph workflow, Docker sandbox and result checks. [React, FastAPI and Gmail](docs/19-architecture.md) run as separate processes on one computer.

[Workspace](docs/15-workspace.md) · [History and comparison](docs/16-history.md) · [API walkthrough](docs/12-api.md) · [How tracing works](docs/observability/README.md) · [Engineering guides](docs/README.md) · [Roadmap](plan.md) · [Test history](progress.md)

## Run locally

Try `Median count` on [tickets.csv](examples/tickets.csv) for a local result of 10. Select the median check for independent verification. [Basic calculations and scope limits](docs/25-basic-scope.md) explains how to switch an unsupported request to a summary or chart.

Use PowerShell in this directory with uv, Python 3.12, Node.js 22 LTS and Docker Desktop in Linux container mode. Copy `.env.example` to `.env` only on initial setup. The [single-file starter prompts](docs/18-errors.md) work without a model key. Set `GEMINI_API_KEY` for free-form questions and follow-ups. You can browse saved results without a model key or Docker.

~~~powershell
uv sync --locked
npm.cmd --prefix frontend ci
docker build -t analyst-sandbox:phase5 ./runner
~~~

### Start the web app

Run each command in its own PowerShell terminal from the repository root. Stop any previous launcher first. Keep the same data directory to retain uploads, history, approvals and checkpoints.

**Terminal 1 · FastAPI and web worker**

~~~powershell
uv run --locked uvicorn analyst.api.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir src
~~~

Check [API status](http://127.0.0.1:8000/) or [Swagger](http://127.0.0.1:8000/docs). FastAPI runs independently of Node and the Gmail worker.

**Terminal 2 · React**

~~~powershell
npm.cmd --prefix frontend run dev
~~~

Open [the workspace](http://127.0.0.1:5173/). Use the same host name on both ports. The client defaults to the API URL in [frontend/.env.example](frontend/.env.example). Use `frontend/.env` to override it. Only put public values in this file.

Sign in with `ANALYST_API_TOKEN` from the root `.env` if configured. Otherwise, FastAPI generates a token on first startup. Copy it in PowerShell and paste it into the React sign-in form.

~~~powershell
Get-Content -Raw "$env:LOCALAPPDATA\AnalystHarness\api-token" | Set-Clipboard
~~~

Clear the clipboard after use. The browser session lasts seven days. Use the same token in Swagger's **Authorize** dialog. Keep both servers on loopback. See [authentication and troubleshooting](docs/17-development.md).

**Terminal 3 · Optional Gmail service**

~~~powershell
uv run --locked python -m analyst.gmail.main
~~~

This starts the Gmail job worker. Polling and delivery are separate opt-ins. See [Gmail commands](docs/19-architecture.md#gmail-commands). Stop any process with Ctrl+C in its terminal.

## Try the ticket example

Drop [tickets.csv](examples/tickets.csv) into the chat. Choose **Analysis options**, select **sum**, enter **count** as the column and ask “What is the sum of the count column?” Expect 131 from nine rows. See the [workspace guide](docs/15-workspace.md) for follow-ups, charts and Excel downloads.

### Equivalent API requests

For API-only use, skip both npm commands and use **Authorize** in [Swagger UI](http://127.0.0.1:8000/docs).

1. Create a conversation with `POST /api/v1/conversations`.
2. Upload [tickets.csv](examples/tickets.csv) to `POST /api/v1/conversations/{cid}/attachments` using the `file` field.
3. Submit this body to `POST /api/v1/conversations/{cid}/messages` using the attachment ID from step 2.

~~~json
{
  "text": "Sum the count column and export the total to Excel.",
  "attachment_ids": ["<attachment UUID>"],
  "check": {"kind": "sum", "column": "count"}
}
~~~

The server returns `202` and a `run_id`. Read `GET /api/v1/analyses/{run}` until the status is `completed`, `waiting` or a failure. Open `/results` and `/report` under that run. The expected total is **131 tickets across nine days**. Use the artifact ID in the output to download the workbook. The [API guide](docs/12-api.md) covers clarification, progress events and error states.

## Continue a conversation

Post `{"text":"Now plot daily counts.","parent_run_id":"<completed run UUID>"}` to the same conversation. The child reuses verified inputs. Include new `attachment_ids` to replace the full set. Use `answer_to` only to answer a pending clarification. See [follow-ups and attachment versions](docs/13-followups.md) for the Gmail flow.

## Gmail

The default mailbox is `analyst.harness@gmail.com`. Polling and outbound mail are disabled by default. To inspect an existing connection, call `uv run python -m analyst.gmail.main status`. For initial setup see [Desktop OAuth](docs/07-gmail.md), [sender approvals](docs/08-senders.md), [intake](docs/09-intake.md), [analysis](docs/10-mail-analysis.md) and [private replies](docs/11-replies.md).

Only new messages from authenticated, approved senders can start work. Mail runs use built-in tools. The first sync establishes a baseline. Manual polling never schedules replies.

## Restart after an interruption

Restart with the same data directory and look up the original run ID. After its five-minute lease expires, the worker resumes safe work from the last checkpoint. An uncertain calculation or model call stops for review. Gmail reconciliation checks Sent without resending. See [recovery and review](docs/14-recovery.md).

## Data and execution

- The server accepts one to eight distinct inputs per question, subject to the combined `ANALYST_MAX_ARTIFACT_BYTES` limit, 16 MiB by default. It snapshots selected files under run-owned IDs.
- Gemini receives the request, clarification, sheet names, headers, row counts and bounded planning context. Data rows and previews stay local. Web callers can explicitly allow generated Python or DuckDB SQL. Scripts run in offline containers and candidate files stay quarantined until independently approved.
- An explicit `check` enables an independent calculation check and an evidence report. A normal tool result has file integrity checks only.
- Select **View Trace** to open the [local Trace Explorer](docs/observability/README.md). It needs no LangSmith key. Optional LangSmith export for web runs requires a key. Set `LANGSMITH_TRACING=false` to disable export. Keep `ANALYST_TRACE_CONTENT=false` unless prompts, model replies, code and state may be shared. Gmail runs never export traces.
- Git ignores `.env` and `var/`. Stored data is unencrypted and OneDrive may sync this directory. Use synthetic demo files or set `ANALYST_DATA_DIR` to a private folder outside synced storage. See [.env.example](.env.example) for settings.

## Development checks

~~~powershell
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked python -m pytest -q
& .\scripts\verify-phase5.ps1
~~~

The quick suite skips optional recipe and Docker tests. The verification script builds the runner, installs the recipe dependencies into an isolated environment, runs the full suite and checks container cleanup. Tests use synthetic mail and fixed model replies.
