# AnalystHarness · Guide for a coding agent

Use this file when you start work in this repository. [plan.md](plan.md) gives the product design and acceptance cases. [progress.md](progress.md) records completed work and test results. [docs/](docs/README.md) explains the implementation with examples.

## What are we building?

A local analyst for CSV and XLSX attachments. One [FastAPI application](src/analyst/api/main.py) accepts web requests. The [Gmail service](src/analyst/gmail/main.py) runs independently. Both use shared services and a durable SQLite queue. Start FastAPI with `uv run --locked uvicorn analyst.api.main:app --host 127.0.0.1`. Use the [API walkthrough](docs/12-api.md) to submit questions, monitor runs and retrieve results. Keep application logic out of HTTP routes and worker loops.

**Example input** — [tickets.csv](examples/tickets.csv) and “How many tickets did we receive in nine days?” Use `"check":{"kind":"sum","column":"count"}` to specify the expected calculation.

**Expected output** — One row with `sum_count = 131`. A count of 9 gives the number of days. [Phase 5](docs/06-checks.md) checks the requested operation and recomputes the result.

## Before you change the code

1. Work in the Desktop `AnalystHarness` repository. Check the current directory and local changes. Preserve the user's work.
2. Read the relevant entry in [progress.md](progress.md) and its linked guide. Check the actual implementation before using a design example.
3. Identify the input, the expected output and one case that should fail. Use small synthetic files so you can check the numbers by hand.
4. Keep the change within the requested phase. Reuse the existing services. Keep modules small and add a short comment when a decision needs an explanation.

## Where does a change belong?

| If you need to change… | Start here | Responsibility |
|---|---|---|
| HTTP or startup | [main.py](src/analyst/api/main.py), [api/](src/analyst/api/), [config.py](src/analyst/config.py) | Validate operator access, settings and request contracts. |
| Conversation and job lifecycle | [services/](src/analyst/services/), [workers/](src/analyst/workers/) | Create, claim, monitor and resume durable requests. |
| Approved email | [gmail/](src/analyst/gmail/) | Authenticate senders, stage inputs and reserve private replies. Keep polling and sending disabled by default. |
| The workflow | [graph/build.py](src/analyst/graph/build.py), [nodes.py](src/analyst/graph/nodes.py), [state.py](src/analyst/graph/state.py), [session.py](src/analyst/graph/session.py) | Select the next step, save progress and resume a pending question. |
| The model request | [graph/planning.py](src/analyst/graph/planning.py), [models/](src/analyst/models/) | Build a small request. Keep LangChain provider settings and error handling in the adapter. |
| Plan or tool rules | [contracts/](src/analyst/contracts/), [tools/](src/analyst/tools/) | Check inputs, names, arguments and allowed operations on the host. |
| A result or report | [reporting/results.py](src/analyst/reporting/results.py), [render.py](src/analyst/reporting/render.py) | Join approved outputs to local previews and render the report. |
| A calculation | [runner/recipes/](runner/recipes/) | Read the staged data, calculate the result and write the file inside Docker. |
| Execution limits | [sandbox/](src/analyst/sandbox/), [runner/entrypoint.py](runner/entrypoint.py) | Prepare a job, start a container, check its output and remove the container. |
| Files and records | [storage/](src/analyst/storage/) | Check ownership and file integrity. Add the next numbered SQL migration for schema changes. |

For a new built-in operation, follow `aggregate` through [Phase 3](docs/04-tools.md). For a new agent action, follow [Phase 4](docs/05-agent.md).

## Keep these rules in place

- **Data access.** Resolve each file ID within its run. Keep the original input copy. Treat file contents, quoted mail and model replies as untrusted input.
- **Model access.** Use Gemini through the model interface. Send only the question, relevant clarification, tool descriptions, necessary file details and limited repair context. Keep data rows, credentials, raw errors and host paths out of prompts and logs.
- **Execution.** Prefer a built-in tool. Generated Python and DuckDB SQL require `allow_code: true` on a web request. Run them only in a fresh, offline container. Keep credentials, host sockets and unrelated files outside it.
- **Results.** A built-in result marked `verified` has passed file checks. A generated result marked `candidate` stays blocked. Only the clean validator can produce a separate approved copy for a checked run. Keep checks out of the model's tool catalog.
- **State.** Use the run ID as the LangGraph thread ID. Keep IDs and small records in checkpoints. Store files and scripts separately. Never let a model choose a host path, database connection or email recipient.
- **Local data.** Keep keys out of source, fixtures and documentation. Git ignores `.env` and `var/`. OneDrive can still sync them. Use synthetic data for demos.

## Run the checks

Use PowerShell at the repository root. The project uses Python 3.12 and `uv.lock`.

~~~powershell
uv sync --locked
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked python -m pytest -q -rs
~~~

The quick suite can skip Docker and recipe tests. For the full suite, start Docker Desktop in Linux mode and run the [verification script](scripts/verify-phase5.ps1).

~~~powershell
& .\scripts\verify-phase5.ps1
~~~

It builds the runner, loads the recipe libraries, runs the tests and checks for leftover containers. Read `var/phase5-tests.xml` for the results. Automated tests use fixed model replies. A live Gemini request is a separate check and uses API quota.

## When you finish

- Record the files changed, the reason and the test results. State which checks used real services, which used fixed replies and which you could not run.
- Update [progress.md](progress.md) when a milestone changes. Add a dated guide under [docs/](docs/) for each completed phase. Link it from [docs/README.md](docs/README.md).
- Write in short, direct sentences. Start with an input and expected output. Walk through one example in execution order. Link each file and quote the few lines that explain the change.
- Update [plan.md](plan.md) if a design decision or acceptance case changes. Keep test history in the progress file.
