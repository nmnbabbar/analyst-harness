# AnalystHarness

Ask a question about CSV or Excel files. LangChain sends Gemini a structured planning request and prepares tool jobs. LangGraph manages the steps and Docker runs the calculations on your computer. See [progress.md](progress.md) for the roadmap.

See the [engineering guide](docs/README.md) for the implementation decisions, worked example and test evidence across phases.

To try the read-only Gmail worker on Windows, follow [Phase 6A setup](docs/07-gmail.md), [approve senders](docs/08-senders.md) and [authorize read-only intake](docs/09-intake.md). With Docker running and Gemini configured, use `uv run --locked analyst gmail process` to sync, stage and analyze eligible requests. Add `--watch` for ongoing polling. [Phase 6C](docs/10-mail-analysis.md) explains how to run a specific calculation check and view the result locally. The worker cannot send replies.

## Run locally

Open PowerShell in the AnalystHarness directory. Install uv if needed. The project pins Python 3.12 and locks dependencies in uv.lock. The file commands work offline after installation.

~~~powershell
uv sync --locked
uv run analyst init
$inputRecord = uv run analyst ingest examples/tickets.csv | ConvertFrom-Json
uv run analyst verify $inputRecord.run_id $inputRecord.artifact_id
~~~

Each ingest creates a new pending run and a private snapshot. Verify returns the stored metadata when the run, artifact, file size and SHA-256 digest match. A failed check exits with code 1. Logs go to stderr and JSON results go to stdout.

Ingest checks the extension and byte limit. The `verify` command checks stored file integrity. Use `ask --check` for an independent calculation check.

## Run the sandbox

Start Docker Desktop in Linux container mode. Run these commands in the same PowerShell session after ingesting the sample above.

~~~powershell
docker build -t analyst-sandbox:phase5 ./runner
uv run analyst tools
uv run analyst tool aggregate $inputRecord.run_id $inputRecord.artifact_id --arg column=count --arg operation=sum
~~~

Rebuild this image when upgrading from Phase 4. See [Phase 3 tools](docs/04-tools.md) to create charts, export to Excel and reconcile two files.

## See a wrong result get rejected

After the image build, run this demo from the project root. It uses fixed model replies and real Docker containers. It needs no API key.

~~~powershell
uv run --locked python examples/phase5.py
~~~

Open the printed report path. The first script incorrectly flags a day with 30 tickets. The independent check rejects that result. Only the day with 31 tickets qualifies. The demo saves the report and workbook together under `var/phase5-demo/`.

## Ask Gemini

Set `GEMINI_API_KEY` locally. Use synthetic files with a header row. Gemini receives your question, any clarification, sheet names, headers and row counts. Treat those as shared information. File contents below the header and calculation previews stay local.

~~~powershell
uv run analyst ask "Sum the count column and export the total to Excel" examples/tickets.csv --check sum --column count --report total.html --save total.xlsx
~~~

Open `total.xlsx`. The sample total is **131**. See the [Phase 4 walkthrough](docs/05-agent.md) for key setup and [Phase 5](docs/06-checks.md) for the check rules and HTML report. Without `--check`, the original workflow still applies. A completed run alone does not establish analytical accuracy.

## Run a script yourself

You can also run your own scripts.

~~~powershell
uv run analyst execute $inputRecord.run_id $inputRecord.artifact_id examples/total.py
uv run analyst execute $inputRecord.run_id $inputRecord.artifact_id examples/total.sql
~~~

Both examples sum the ticket counts to 131. The CLI returns an attempt ID, elapsed milliseconds and a candidate ID. The candidate is a quarantined Parquet file stored under the data directory in artifacts/<candidate_id>. The attempts table links it to the input and script. A failed job returns an error code and exits with status 1.

Python reads /input/data0.csv or /input/data0.xlsx and writes /work/result.parquet. SQL accepts a single SELECT over data0. The SQL loader reads the first worksheet of an XLSX file. Script size is limited to 64 KiB. Use --timeout 5 for a five-second execution deadline, with a default and maximum of 30 seconds. Docker creation and removal have separate deadlines.

The host calls Docker directly with argument lists. Each container runs as UID 10001 with one CPU, 1 GiB of memory, a 64-process limit, disabled networking, a read-only input copy and 128 MiB of temporary workspace. Results are limited to the smaller of the configured artifact limit and 16 MiB. The host checks framing and Parquet markers. Candidates stay blocked from subsequent execution pending independent data validation.

Run integration checks after building the image.

~~~powershell
$env:ANALYST_TEST_DOCKER = "1"
uv run --locked --with-requirements runner/requirements.txt python -m pytest -q
~~~

## Configuration

The manual commands and saved results work without a key. Copy .env.example to .env for local overrides. Environment variables take precedence.

### LangSmith tracing

Set `LANGSMITH_API_KEY` in the ignored `.env` file. For the AWS workspace,
use `LANGSMITH_ENDPOINT=https://aws.api.smith.langchain.com`,
`LANGSMITH_AGENT_ID=harness` and `LANGSMITH_AGENT_ENVIRONMENT=local`.
Remove `LANGSMITH_PROJECT` when using an agent. For older workspaces, omit
the agent settings and set `LANGSMITH_PROJECT` instead.

Open **Harness > Tracing > Local**. Select a trace and press **D** for
Details. The CLI run ID is the LangSmith `thread_id` for both ask and resume.
By default only structure and timing are traced. To inspect a synthetic run:

~~~powershell
uv run analyst ask "Sum the count column" examples/tickets.csv --trace-content
~~~

The flag applies to one ask or resume. It sends prompts, model replies, tool
arguments, generated code and graph state to LangSmith. Use only with data
you may share there. `ANALYST_TRACE_CONTENT=true` enables this for every run.
Table previews are loaded locally after graph execution. Raw exception
messages are suppressed. The status command stays local.
Set `LANGSMITH_TRACING=false` to disable export. Without a key it is off.

| Variable | Default | Purpose |
|---|---|---|
| ANALYST_DATA_DIR | var | Local SQLite database and snapshots, resolved from the working directory |
| ANALYST_MAX_ARTIFACT_BYTES | 16777216 | Maximum bytes per input |
| ANALYST_LOG_LEVEL | INFO | DEBUG, INFO, WARNING or ERROR |
| GEMINI_API_KEY | empty | Google AI Studio key for ask and resume |
| ANALYST_GEMINI_MODEL | gemini-3.1-flash-lite | Model for planning and optional code generation |

Use a private directory on a local filesystem supporting hard links such as NTFS. Stored files are unencrypted. Use synthetic data. Never commit state, secrets or private examples.

## Where to read the code

1. src/analyst/cli.py connects commands to settings, logging and storage.
2. src/analyst/contracts/ defines run records, plans and execution messages. Plan validation checks names and dependencies. The tool registry in src/analyst/tools validates parameters before execution.
3. src/analyst/storage/db.py applies numbered SQL migrations in a transaction. Add new numbered files for schema changes. Keep transaction statements outside the SQL files.
4. src/analyst/storage/artifacts.py streams inputs to temporary files and publishes UUID-named snapshots. Run and artifact rows commit together. SQL errors remove the published file. An abrupt process exit between file creation and commit can leave an unreferenced file.

## Development checks

~~~powershell
uv run --locked pytest -q
uv run --locked ruff check
uv run --locked ruff format --check
uv build --wheel
~~~

The default test environment skips recipe cases unless the runner libraries are installed. Use the command above with --with-requirements for recipe coverage. Tests use temporary databases and synthetic files. Update progress.md after completing each milestone.
