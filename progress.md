# AnalystHarness progress

**2026-12-28 · Basic live checks complete · Portfolio walkthrough pending**

Read the [engineering guide](docs/README.md), [foundation notes](docs/01-foundation.md), [sandbox notes](docs/02-sandbox.md) and [test evidence](docs/03-tests.md).

Older entries describe the interfaces available at the time. Use the [current API guide](docs/12-api.md) for running the application.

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

Configured AWS Harness Local in [tracing.py](src/analyst/graph/tracing.py) through [settings](src/analyst/config.py). Added per-call content capture to ask and resume (now configured through settings). See [README](README.md) for privacy and setup. A synthetic ticket run used a fixed Gemini response and real Docker. The local total was 131. LangSmith returned 23 successful runs with the expected prompt, plan and aggregate arguments. The quick suite passed 59 tests and skipped 31 optional cases.

## Responsibility cleanup (2026-12-26)

For the nine-day ticket example, the expected sum remains 131. The [module guide](docs/README.md#where-to-change-a-behavior) maps graph routing, node execution, sandbox staging, database records and reporting to their modules. Both CLI export paths now use the same approval and integrity checks. The validator separates numeric parsing, reference calculation and comparison.

The full verification script passed 101 tests including 14 real Docker cases. No new containers remained. New tests cover changed file contents, quarantined exports, wrong extensions and overwrite protection. Ruff lint, complexity and formatting checks passed. Model replies and trace capture were simulated. No live Gemini or LangSmith request was needed for this refactor.

## Phase 6A · Read-only Gmail sync (2026-12-26)

The [Gmail guide](docs/07-gmail.md) walks through Desktop OAuth, a first sync with zero historical messages and a test delivery. The [CLI](src/analyst/main.py) uses [mailbox settings](src/analyst/config.py) and the [Gmail adapter](src/analyst/gmail/). The refresh token belongs in Windows Credential Manager. The [migration](src/analyst/storage/migrations/005_gmail.sql) adds a mailbox cursor and unique message IDs. Poll once or every 60 seconds. The worker records untrusted arrivals only. Existing analysis commands still work independently.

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

## Phase 6D · Private threaded replies (2026-12-26)

The [reply guide](docs/11-replies.md) covers local preview, read and send consent, one-run delivery, opt-in automatic replies and uncertain sends. A unique outbox reservation precedes each send. The worker checks current approval and the original sender, excludes CC and BCC, and attaches only eligible verified outputs.

One authorized live Gmail reply reported 131 tickets across nine days. Gmail changed the RFC Message-ID. The first verification flagged that difference. The corrected verifier used Gmail's returned provider ID and confirmed the original thread, parent message, subject and sole recipient. A separate read of the Sent copy confirmed the exact body, zero attachments and one matching sent reply. No resend occurred. Continuous delivery remains off.

The full suite passed 187 tests including 15 real Docker cases before the verifier adjustment. No new analyst containers remained. The final focused suite passed 66 tests with simulated Gmail delivery, including a rewritten Message-ID, timeout recovery and opt-in processing. Ruff lint and formatting passed.

## Phase 6E · FastAPI and shared application services (2026-12-26)

The [API guide](docs/12-api.md) describes the single application entry point, operator token, web uploads, Gmail administration, queue, events, reports and downloads. Removed the application CLI, console script and command parsers. Both channels register work through the same request service. SQLite migration 010 imports prior Gmail requests without scheduling analysis or replies. Polling and sending remain off by default.

The full verification script passed **200 tests, including 15 real Docker cases**, with no new analysis containers left behind. Fixed model replies and synthetic Gmail transport exercised the queue, sender checks and private outbox. An isolated copy of the existing databases preserved the approved sender, sync cursor, reply history and verified total of 131 tickets. The saved report, download and reply preview were accessible without live Gmail or Gemini calls. No mail was sent during this phase.

A loopback Uvicorn smoke test verified health, Swagger UI, typed OpenAPI responses, token enforcement, conversation creation, CSV upload, saved results and Sent status. The server stopped cleanly. The offline wheel build included the application and all ten migrations with no console entry point. Ruff lint and formatting checks passed.

## Phase 6F · Conversations and attachment versions (2026-12-26)

[The follow-up guide](docs/13-followups.md) covers web parent runs, scoped Gmail conversations, pending questions and file choices. A clarification resumes its own checkpoint. A follow-up takes fresh snapshots and a new budget. The planner sees at most four prior turns on the selected branch. A changed attachment set with unclear intent prompts for a choice before analysis. Revocation blocks reuse and delivery, including after reapproval.

[Migration 011](src/analyst/storage/migrations/011_followups.sql) was tested on an isolated copy of the saved databases. The HTTP smoke test confirmed that the 131-ticket run remained accessible as version 1, the prior reply retained its Sent status and no analysis or delivery was queued. The offline wheel included both follow-up modules and the migration. Ruff lint and formatting checks passed. No live Gmail or Gemini calls were made.

The full verification script passed **207 tests, including 16 real Docker cases**. No new analysis containers remained. [The chart test](tests/test_docker_graph.py) used fixed model plans and real Docker calculations. The corrected CSV changed the sum from 100 to 80 and produced a different chart. Downloading the original PNG again returned identical bytes. [Thread tests](tests/test_followups.py) used synthetic Gmail messages and verified separate reservations for a question and its final answer.

## Phase 6G · Execution recovery (2026-12-27)

[Recovery](docs/14-recovery.md) now reconciles expired leases with saved graph state, restores completed attempts and independent checks, and blocks replay when a model call or sandbox attempt has an unknown outcome. Cleanup requires an exact database reservation, Docker label and container name. Gmail checks uncertain submissions against Sent before any further action. Polling and sending remain off by default.

[Forced-exit tests](tests/test_recovery.py) stop a separate worker at a model call, a running sandbox attempt and a committed calculation. The focused suite passed 40 tests including older interrupted jobs, changed output files, Gmail reconciliation and the API. These used fixed model replies and simulated Gmail transport. The Uvicorn startup test used a temporary copy of the saved databases. Migration 012 retained the 131-ticket result and the original Sent record without scheduling work. Ruff checks passed and the offline wheel included the recovery modules and migration. No live Gmail or Gemini calls were made.

The full verification script passed **216 tests including 18 real Docker cases**. The Docker tests recovered the saved independent calculation check after a forced worker exit without launching another calculation, protected the active container and removed the expired one. No new analysis containers remained. The focused run also covered two tests added after full-suite collection.

## 27 December 2026 · Phases 7A and 7B

The [workspace](docs/15-workspace.md) supports uploads, recent web chats, follow-ups, clarification replies, live progress, interactive previews, verification evidence and file downloads. FastAPI serves the optional production build and a bounded recent-chat query. Gmail and worker behavior are unchanged.

The TypeScript and Vite build passed. Seven Vitest tests used simulated DOM and HTTP responses. Twenty API and follow-up tests passed with the built workspace, temporary storage and fixed replies. Ruff checks and formatting passed on the changed Python files. Browser access was unavailable for visual review. No live Gemini, Gmail or Docker run was performed.

## 27 December 2026 · Phase 7C

[Conversation management](docs/16-history.md) adds paginated message search across web and Gmail, file versions, web follow-ups from earlier analyses and side-by-side comparison. The workspace uses the existing snapshots and result checks. Gmail history is read-only.

The production build and unused-code checks passed. All nine frontend tests passed with simulated HTTP and DOM interaction. All 21 API and follow-up tests passed against the built workspace using temporary SQLite files, synthetic mail and fixed model replies. Ruff passed on the changed Python files. Live browser, Gmail, Docker and Gemini validation remain separate.

## 27 December 2026 · Phase 7D

[Development startup](docs/17-development.md) launches Vite and FastAPI together. A short-lived workspace credential replaces manual token entry in development. The built frontend uses FastAPI sign-in and a seven-day HTTP-only cookie. The original operator bearer API remains available. Removed the React connection dialog and credential storage.

All 11 frontend tests and 44 focused backend tests passed. The production build, Ruff checks and formatting passed. The Windows launcher started real loopback servers on isolated ports, searched through the proxy and cleaned up its test data. Port 8000 was occupied and left untouched. HTTP tests covered the sign-in page and cookies. The browser UI and live Gemini, Gmail and Docker analyses were not exercised.

## 27 December 2026 · Terminal logging

The [launcher timeline](docs/17-development.md#terminal-logs) shows correlated HTTP, queue, graph, model, tool, check, recovery and delivery events. JSON remains available through `ANALYST_LOG_FORMAT=json`. The [logging tests](tests/test_logging.py) check event ordering, resumed runs, failures and sensitive-field exclusion.

The isolated launcher check showed startup and the authenticated proxy request. A 56-test backend run passed, followed by 44 overlapping logging, API and mail tests after formatting and mail instrumentation changes. Ruff passed. The graph used deterministic model and sandbox responses. No live mail, model or Docker analysis ran.

## 27 December 2026 · Phase 7E

[Local requests and error handling](docs/18-errors.md) covers single-file starter prompts, missing-column clarifications and recovery messages. Migration 013 marks local jobs so a worker without Gemini credentials can run them while leaving model-dependent jobs queued. Rejected plans record a sanitized reason and call number under the run ID.

The backend suite passed 190 tests and skipped 36 optional tests. All 12 frontend tests passed with simulated HTTP and DOM interactions. The production build and Ruff checks on the changed Python files passed. Three separate Docker tests passed. With Gemini disabled, the runner produced both charts, verified the ticket total of 131 and exported grouped sums to Excel. The plan repair case used fixed replies. FastAPI returned a healthy status after reload. No live Gemini, Gmail or manual browser test was run.

## 27 December 2026 · Phase 7F

[Three processes for one operator](docs/19-architecture.md) replaces the combined launcher, static hosting, Vite proxy and HTTP mailbox administration. [React](frontend/src/Session.tsx) uses a seven-day cookie. [FastAPI](src/analyst/api/main.py) owns the web queue. The [Gmail entry point](src/analyst/gmail/main.py) owns mail jobs, OAuth and delivery. Claims, recovery and cleanup use the conversation channel and mailbox. The existing data schema and stored history remain in use.

The quick suite passed 192 tests with 37 skipped before adding the standalone Docker case. Concurrent worker tests used a barrier, temporary SQLite files and simulated providers. Three selected Docker tests passed. A separate Gmail process handled synthetic intake without a web server and calculated 41. The web analyses produced charts, a checked total of 131 and an Excel workbook. No live Gmail or Gemini calls were made.

All 12 React tests passed with simulated HTTP and DOM interaction. The TypeScript and Vite build passed. The npm scripts use the Vite runner loader because the default loader could not read a parent directory on this machine. Ruff checks and formatting passed. The live API root, frontend entry module and credentialed CORS preflight responded on the expected ports. Interactive browser sign-in was not tested manually.

## 28 December 2026 · Phase 8

[Three agent demos](docs/20-agent-demo.md) cover local charts and clarification, generated Python with independent checks, and Gmail replies in read-only history. The [graph](src/analyst/graph/nodes.py) reuses the validated plan after a retryable script execution or check failure. The controlled spike repair now takes three model calls instead of four. A clarification can use the remaining call. [Results](frontend/src/Results.tsx) explains a failed repair and shows the run ID.

The full backend run passed 241 tests with Docker and the recipe dependencies. A separate run of the updated graph and reply tests passed 39 tests, including the added clarification budget case. Counts overlap. All 14 frontend tests passed with simulated HTTP and DOM interaction. The production build, Ruff checks and formatting checks on changed Python files passed.

Docker ran the scripts, isolation tests and independent checks. Model responses and Gmail transport were simulated. The standalone Gmail process used synthetic intake. No live model call, real email or manual browser walkthrough was performed.

## 28 December 2026 · Phase 9

[Visual agent trace](docs/observability/README.md) adds a read-only timeline for live and saved web and Gmail requests. Migration 014 extends the event log. The existing SSE endpoint supplies tool names, routing reasons, timing, independent checks, repair attempts and recorded model call counts. The UI marks missing historical measurements as unavailable.

All 242 backend tests and 18 frontend tests passed. The production build and Ruff checks passed. Docker ran the spike repair with fixed model replies. A headless Edge preview of the production build used those recorded events with simulated HTTP responses. The rejected check, repaired script and passing check were visible in order. Gmail transport was simulated. No live Gemini or Gmail request was made.

## 28 December 2026 · Phase 9B

[Trace Explorer](docs/observability/README.md) replaces the popup with a dedicated page. The inspector connects file profiles, validated plans, tool inputs, generated scripts, verification records and approved results. Migration 015 links new events to plan steps and attempts. The authenticated trace service reads scripts on demand and compares replacement code with the previous failed or rejected script. Older runs can lack exact step links. No new service or model call was added.

All 243 backend tests and 20 frontend tests passed. The production build passed. Headless Edge displayed the saved Docker repair events and code comparison on desktop and the stacked layout at 390 pixels. Browser previews used simulated HTTP responses from the test records. The test suite used fixed model replies and simulated Gmail transport. No live Gemini or Gmail request was made.

## 28 December 2026 · Phase 10A

The [evaluation dataset](evaluations/cases.json) maps 14 cases to 12 automated tests. Added a Python-specific denial case in [graph tests](tests/test_graph.py). The [results guide](docs/22-evaluation.md) records outcomes, timing, limitations and replay instructions.

All 12 selected tests passed in 109.28 seconds using a fresh pytest directory. Ten used Docker. Model responses and Gmail transport were simulated. Ruff lint and formatting passed on the changed test file. Live performance remains unmeasured.

## 28 December 2026 · Phase 10B

The [benchmark harness](docs/23-benchmark.md) submits the dataset directly and saves each run in an isolated batch. The [generated Markdown report](evaluations/results.md) links to the local traces and records individual times, tool steps, model calls and verification outcomes.

All 14 cases passed in 117.63 seconds. Docker ran the tools with fixed model replies and synthetic mail. No live Gemini or Gmail requests ran. A fresh API session reopened all 14 traces and their Python scripts. Ruff checks passed. The browser was not exercised.

## 28 December 2026 · Phase 10C

The [benchmark report](evaluations/results.md) now includes [aggregate metrics](docs/24-metrics.md). Batch `20261228T120421Z-910c6b` passed 14 cases in 109.19 seconds. All 14 tool sequences and four verification sequences matched. Two of four retried workflows completed. The other two received deliberately incorrect replacements and stopped safely.

Mean case time was 7.698 seconds and nearest-rank p95 was 13.844 seconds. Five cases used zero model calls. The batch used 20 simulated calls in total. Docker ran the tools. Gmail was simulated and token use was unavailable. Six metric tests, Ruff checks and replay of all 14 traces passed.

## 28 December 2026 · Phase 10D

[Basic scope and live checks](docs/25-basic-scope.md) adds median to the existing aggregate and independent check paths, recognizes common operation names and offers one local replacement for unsupported requests. The [final live batch](evaluations/live-results.md) passed three scenarios with Docker and two Gemini calls. Earlier attempts exposed a provider outage, an unusable upload request and an interrupted inspection. See the guide for all reports. No live email was sent.

The full suite passed 257 backend tests including 24 Docker cases. The frontend passed 20 tests and its production build. Overlapping focused runs passed 58 graph and check tests and, after the last clarification changes, 11 routing tests. Ruff passed. The browser was not manually exercised.

## Remaining milestones

- [x] 8. Demonstrate local routing, generated Python, sandbox checks, repair and Gmail intake.
- [x] 9. Add a read-only visual trace for live and saved web and Gmail runs.
- [x] 9B. Open a separate Trace Explorer page and inspect evidence, scripts and repairs.
- [x] 10A. Define 14 scenarios and record controlled test results.
- [x] 10B. Run cases directly from the dataset and retain trace links.
- [x] 10C. Report accuracy, usage, latency and recovery metrics.
- [x] 10D. Record the basic live Gemini and Docker checks separately. Gmail remains simulated.
- [ ] 11. Prepare the portfolio walkthrough, architecture diagram, video and results.

For each milestone, update this summary and add a dated guide under docs/ explaining changes, decisions, test results, simulated components and remaining work.
