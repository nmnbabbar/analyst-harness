# AnalystHarness progress

**2026-12-26 · Phase 6C complete · Next up is Phase 6D, private threaded replies**

Read the [engineering guide](docs/README.md), [foundation notes](docs/01-foundation.md), [sandbox notes](docs/02-sandbox.md) and [test evidence](docs/03-tests.md).

## Phase 1 — Project foundation

- [x] Initialize local Git repository and Python 3.12 package with uv.lock.
- [x] Add environment configuration, example settings and structured JSON logs.
- [x] Define Pydantic contracts for plans, run records, artifacts and execution.
- [x] Add transactional SQLite migrations, run metadata and artifact ownership.
- [x] Stream CSV and XLSX inputs to size-limited snapshots with SHA-256 checks.
- [x] Support init, ingest and verify commands with a synthetic ticket dataset.
- [x] Document setup and test the foundation.

### Verification

- Python 3.12.13 on Windows. All 15 pytest tests passed, including changed files, wrong run IDs, rejected sizes, failed inserts and migration rollback.
- Ruff lint and formatting checks passed.
- Registered examples/tickets.csv and verified it in a separate process.
- Built the wheel and confirmed it includes the initial SQL migration.

## Phase 2 - Sandbox execution (2026-12-25)

- [x] Build the Linux runner image with Python, pandas, DuckDB and PyArrow.
- [x] Stage run-scoped copies, enforce resource limits and remove containers.
- [x] Add the execute CLI command, Python and SQL examples and execution history.
- [x] Apply migration 002 and quarantine bounded Parquet candidates.
- [x] Exercise success, isolation, malformed output, script failure and timeout.

### Verification

All 26 tests passed on Windows with Docker Desktop, including six live integration cases. The Python and DuckDB examples both returned 131 tickets when checked in a separate container. The isolation test confirmed UID 10001, loopback-only networking, read-only root and input mounts, and the 1 GiB memory limit. The final Docker inventory showed zero remaining analyst containers.

### Open items

- Add orphan cleanup and recovery for abrupt worker termination before persistent jobs.
- Custom script candidates still need independent analytical checks. Phase 3 checks built-in file structure.
- The local filesystem must support hard links. Keep synthetic files in the demo.

## Phase 3 - [Reusable tools](docs/04-tools.md) (2026-12-25)

- [x] Register nine built-in operations and two script backends. Validate input counts and arguments.
- [x] Inspect sheets, profile columns, clean tables and flag duplicate keys.
- [x] Aggregate data, compare periods and reconcile two files in one run.
- [x] Read back built-in results, chain tables and save PNG or XLSX output.
- [x] Keep custom script results quarantined. Add CLI examples and synthetic invoice files.
- [x] Build the Phase 3 image and run all seven live Docker tests.

### Verification

**41 tests passed in 30.26 seconds.** The saved report confirms 34 local tests and seven live Docker tests, with zero failures, errors or skips. The verification script found no new analysis containers after the run.

The new Docker test added the nine daily counts, checked the total of 131 and passed that result to the Excel export tool. The local tests also confirmed an outstanding balance of 110 and one unmatched payment.

The original report is in `var/phase3-tests.xml`. The Phase 3 script now runs the current suite.

## Phase 4 - [Ask Gemini to plan an analysis](docs/05-agent.md) (2026-12-25)

- [x] Add the Gemini adapter, local tool checks and LangGraph workflow.
- [x] Add `ask`, `resume` and `status`. Save plans, progress and pending questions in SQLite.
- [x] Separate sheet metadata from row previews. Keep calculation data local.
- [x] Allow one repair and one clarification. Limit each run to six successful steps and four model calls.
- [x] Allow an optional last Python or SQL step in Docker. Keep its output quarantined.

### Verification

A live Gemini request selected `aggregate` and `export_excel`. Docker ran both tools. We reopened `var/phase4-demo/tickets.xlsx` and checked the value **131** in cell A2.

**62 tests passed in 61.69 seconds**, including ten Docker cases. No tests failed or skipped. No new analysis containers remained. [verify-phase4.ps1](scripts/verify-phase4.ps1) builds the image and saves `var/phase4-tests.xml`. The automated suite uses fixed model replies. Ruff and the lockfile check passed.

The CLI can resume a pending question. Recovery after a forced process stop remains open. The agent has no Gmail access yet.

## Phase 5 - [Independent checks and HTML reports](docs/06-checks.md) (2026-12-25)

- [x] Select the expected calculation with `--check`. Keep the rule fixed through repairs and clarification.
- [x] Run a clean Docker validator with the original input, a proposed result and the rule. Keep proposed files in quarantine.
- [x] Check the seven-day ticket rule or one whole-column sum, count, mean, minimum or maximum. Create a new approved table only on a pass.
- [x] Store each verdict, the rule version, source, attempt, candidate and supporting facts in SQLite. Render a local HTML report with `--report`.
- [x] Add a repeatable [offline demo](examples/phase5.py) and a [full verification script](scripts/verify-phase5.ps1).

### Verification

**95 tests passed in 138.03 seconds**, including 14 Docker cases. No failures, errors, skips or new analysis containers remained. See [the saved test report](var/phase5-tests.xml). Ruff lint, formatting and the lockfile check passed.

The demo used fixed model replies and real containers. The first script flagged both 30 and 31. A separate validator rejected it. After one repair, only January 9 qualified. Tests confirmed missing dates withhold the workbook, two bad proposals block the chart, and a wrong row-count plan cannot satisfy a sum check. Phase 5 used no live Gemini request.

Checks are opt-in and cover one original table. A completed run without a check does not guarantee the calculation is correct. Arbitrary scripts, grouped calculations and joins still need dedicated rules. Crash recovery remains open.

## LangChain migration (2026-12-26)

The [Gemini adapter](src/analyst/models/gemini.py) now uses LangChain structured output. The [registry](src/analyst/tools/registry.py) defines LangChain tools that prepare Docker jobs. The CLI and planner share their schemas and input limits. LangGraph still controls validation, checkpoints, repair and independent checks. See the [tool guide](docs/04-tools.md) and [agent guide](docs/05-agent.md).

The verification script passed 97 tests with fixed model replies, including 14 real Docker cases. No new containers remained. A follow-up run passed 14 provider and registry tests including an additional truncated-reply case. The standalone Docker export test passed again after the tracing change. Ruff checks passed. The final Gemini tests use an injected mock transport. No authenticated live model run was performed.

## LangSmith agent tracing (2026-12-26)

Configured AWS Harness Local in [tracing.py](src/analyst/graph/tracing.py) through [settings](src/analyst/config.py). Added per-call content capture to [ask and resume](src/analyst/graph/commands.py). See [README](README.md) for privacy and setup. A synthetic ticket run used a fixed Gemini response and real Docker. The local total was 131. LangSmith returned 23 successful runs with the expected prompt, plan and aggregate arguments. The quick suite passed 59 tests and skipped 31 optional cases.

## Responsibility cleanup (2026-12-26)

For the nine-day ticket example, the expected sum remains 131. The [module guide](docs/README.md#where-to-change-a-behavior) maps graph routing, node execution, sandbox staging, database records and reporting to their modules. Both CLI export paths now use the same approval and integrity checks. The validator separates numeric parsing, reference calculation and comparison.

The full verification script passed 101 tests including 14 real Docker cases. No new containers remained. New tests cover changed file contents, quarantined exports, wrong extensions and overwrite protection. Ruff lint, complexity and formatting checks passed. Model replies and trace capture were simulated. No live Gemini or LangSmith request was needed for this refactor.

## Phase 6A · Read-only Gmail sync (2026-12-26)

The [Gmail guide](docs/07-gmail.md) walks through Desktop OAuth, a first sync with zero historical messages and a test delivery. The [CLI](src/analyst/cli.py) uses [mailbox settings](src/analyst/config.py) and the [Gmail adapter](src/analyst/gmail/). The refresh token belongs in Windows Credential Manager. The [migration](src/analyst/storage/migrations/005_gmail.sql) adds a mailbox cursor and unique message IDs. Poll once or every 60 seconds. The worker records untrusted arrivals only. Existing analysis commands still work independently.

The full verification script passed 110 tests including 14 live Docker cases and [nine Gmail tests](tests/test_gmail.py). No new analyst containers remained. Ruff lint and formatting passed. Gmail API calls, browser consent, credential storage and model responses were simulated. A separate synthetic exchange exercised Google's OAuth library with a fake callback and token response.

Live verification on 26 December used the Desktop client and the dedicated Gmail account. Google initially blocked consent until the developer added the mailbox to the test-user list. The next attempt verified the mailbox and saved credentials in Windows Credential Manager. A separate process established a baseline with zero historical messages. Subsequent polls used incremental sync.

After the user sent a test email, a live poll found one new message. An immediate repeat in a fresh process found zero. SQLite contained one message ID and one thread ID. The test used one-shot commands and stopped after verification. No message bodies or attachments were downloaded and no reply was sent.

## Phase 6B · Sender approval (2026-12-26)

The [sender guide](docs/08-senders.md) covers the mailbox-specific SQLite list, local CLI commands, authentication checks and pending requests. The live database has one explicitly approved sender. The previously delivered test message passed the new header check using real Gmail metadata. It remained outside the queue because it predated approval. No new live delivery was used to test queue insertion.

All 37 Gmail tests passed with simulated Gmail responses and real SQLite. The quick suite passed 98 tests and skipped 31 optional cases. Ruff lint and formatting passed. The tests cover unknown and forged addresses, repeated delivery, revocation during polling, cancellation and retry. The next step is to extract the question and attachments from approved requests before connecting the agent and enabling replies.

## Phase 6B · Question and attachment intake (2026-12-26)

The [intake guide](docs/09-intake.md) covers read-only consent, a separate ingest command, question extraction, file checks and transactional storage. The metadata-only sync command still works. Removing a sender cancels their staged requests.

The live test used the approved account and Gmail read-only access. One new delivery passed authentication. The saved question exactly matched “How many tickets did we receive in nine days?” and the 141-byte CSV matched [tickets.csv](examples/tickets.csv) byte for byte. A fresh process reported zero new messages and no additional runs. The run remains pending. No model call or outbound email was made. A separate synthetic Excel workbook survived staging and reopened with two rows totaling 41.

The full verification script passed 162 tests including 14 real Docker cases. No new analyst containers remained. Ruff lint and formatting passed. Automated Gmail and model responses were simulated. All 22 intake tests passed again after tightening whitespace handling in the reply parser.

## Phase 6C · Analyze approved email (2026-12-26)

The [analysis guide](docs/10-mail-analysis.md) covers `gmail analyze` for staged requests and `gmail process` for sync, intake and analysis. The worker reuses the original run and attachment IDs, rechecks sender approval when claiming work, and separates waiting requests from new work. Email runs use built-in tools with remote tracing disabled. Sending is still unavailable.

The live Phase 6B request ran through Gemini and Docker. The operator-selected sum check on the count column passed with **131 tickets across nine rows**. Gemini made one planning call. A fresh process read the saved check, rendered [the local report](var/phase6-demo/1361e9f7-73aa-425a-a75d-bc20b70edaf2/report.html) and verified the headline. Repeating dispatch found no work. No reply was sent and no background worker was left running.

The full verification script passed 171 tests including 15 real Docker cases. No new analyst containers remained. Automated tests used simulated Gmail and Gemini responses. A separate run of 57 dispatch, graph, intake and storage tests passed after adding the mid-run revocation case and disabling tracing during local resume of email requests. Ruff lint and formatting passed.

## Remaining milestones

- [ ] 6. Connect the dedicated Gmail inbox with private, threaded replies.
- [ ] 7. Expose redacted run history and plan revisions in the FastAPI dashboard.
- [ ] 8. Add the read-only PostgreSQL connector and mixed-source analysis.
- [ ] 9. Benchmark the six scenarios and variants, test recovery and prepare portfolio documentation.

For each milestone, update this summary and add a dated guide under docs/ explaining changes, decisions, test results, simulated components and remaining work.
