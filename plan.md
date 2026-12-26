# AnalystHarness · Project plan

25 December 2026 · [Progress and test results](progress.md) · [Coding guide](agent.md) · [Walkthroughs](docs/README.md)

This roadmap follows the original email analyst design and low-level design. It includes the later choice of Gemini and the explicit check rules introduced in Phase 5.

## What will the user receive?

An approved tester forwards a spreadsheet to one dedicated Gmail inbox and asks a question.

> Which invoices still need payment?

The analyst should reply privately in the same thread.

> **B and C have a total outstanding balance of 110.** B owes 30 and C owes 80. A is settled. Payment D for 10 has no matching invoice. I excluded it from payments against known invoices.

Show the answer first. Include the filter, denominator and exclusions where relevant. Add a chart or review workbook if it helps the user act. Ask one focused question when different definitions would change the answer.

## Current implementation

| Phase | Input | Output |
|---|---|---|
| [1 · Storage](docs/01-foundation.md) | Local CSV or XLSX | A saved input, run ID, file ID and checksum |
| [2 · Sandbox](docs/02-sandbox.md) | A file and Python or SQL | A result held for review |
| [3 · Tools](docs/04-tools.md) | Tool name, settings and file IDs | A table, chart or workbook |
| [4 · Agent](docs/05-agent.md) | A question and files | Gemini plan, saved LangGraph state, results or a pending question |
| [5 · Verification](docs/06-checks.md) | One original table, an explicit rule and a proposed answer | A check record and an approved table or a reason to withhold it. An optional HTML report shows the evidence. |

### How the parts fit together

~~~text
CLI or approved Gmail request
    -> Verify ownership and save the input version
    -> Inspect in Docker
    -> Ask Gemini for a plan
    -> Check tool names, inputs, arguments and limits
    -> Execute one step per container
    -> For a checked run, verify the proposed calculation in a fresh container
       -> Wrong answer: one repair, then recheck or stop
       -> Insufficient coverage: withhold the conclusion
       -> Pass: save a separate table for charts and exports
    -> Render a requested report from checked facts
    -> Queue a private reply in Phase 6D (planned)
~~~

The graph controls order. The registry controls allowed tools. Storage maps file IDs to saved copies. Docker stages only the required inputs. Keep credentials, raw mail and data rows out of prompts. Keep API clients, scripts and workbook bytes out of checkpoints.

Use one local worker. Keep the application records in `var/app.sqlite`, LangGraph checkpoints in `var/checkpoints.sqlite` and saved files in `var/artifacts/`. A run owns the question and input versions. Each attempt gets a separate workspace. Each independent check links a source, attempt, candidate, rule version and verdict.

Each run allows four model calls, one clarification, one repair and six successful steps. Each graph invocation has a three-minute deadline. Each container runs offline with one CPU, 1 GiB of RAM, a 64-process limit and up to 30 seconds of execution time.

### Limits after Phase 5

The caller must select `--check` for an independent calculation check. The current rules cover one whole-column sum, count, mean, minimum or maximum and the seven-day ticket rule. Only checked calculations can produce an evidence report. Ordinary tools still check file structure. Grouped calculations, reconciliation, joins and new script rules need independent references before their conclusions can enter a checked report.

## Remaining phases

### 6 · Gmail and recovery

Phase 6A uses a [local Gmail worker](docs/07-gmail.md) with metadata access. Start at the first successful sync and skip older mail. Run once or poll every 60 seconds. Phase 6B [stages approved requests](docs/09-intake.md) with read-only consent. Phase 6C [runs the graph](docs/10-mail-analysis.md) for ready requests with active sender approval. Sending needs separate consent later.

- Poll one dedicated account. Check sender authentication and the [local SQLite approval list](docs/08-senders.md) for every message, including follow-ups. Only consume pending requests while approval is active. Ignore automated mail and the analyst's own messages. Preserve the sync position across restarts.
- Use the forwarder's own question. Treat quoted text, workbook cells and tool output as data. Check attachment limits and reject unsafe or unsupported files.
- Identify a conversation by mailbox, verified requester and Gmail thread. Match each clarification to a pending question. A follow-up starts a child run with its own budget. Reuse only authorized inputs. Ask which version to use if a replacement file is ambiguous.
- Deduplicate messages by mailbox and provider message ID. Claim jobs with an expiry. Check unfinished attempts before starting another container. Recover committed results and clean up abandoned containers owned by the worker.
- Save a unique reply record before sending. The mail adapter selects only the verified requester. Match the thread, subject and reply headers. Check sent mail before retrying an uncertain send.

**Done when** duplicate delivery and a restart produce one private reply. An instruction in a workbook cannot redirect it. A follow-up updates both the numbers and the chart.

### 7 · Local developer dashboard

Use FastAPI and Jinja on localhost. Show plan revisions, attempts, timing, failed checks and supporting evidence. Keep personal data, secrets and raw errors out of the default view. Give the dashboard read-only access. Disable sending during replay.

**Done when** a reviewer can follow the original input through a failed check, repair and approved result from one run ID.

### 8 · Read-only PostgreSQL

Use a separate demo database. Allow approved views and query shapes with bound filter values. Enforce read-only transactions, deadlines and row limits. Save a minimal snapshot. Perform custom joins in DuckDB inside Docker. Keep connection details on the host.

**Done when** the two database cases below pass and a request for an unauthorized table is denied.

### 9 · Evaluation and portfolio demo

Use one base case and four variants per scenario for 30 cases. Include reordered rows, missing inputs, ambiguous definitions and untrusted instructions. Run with built-ins alone and with generated code enabled. Record model and prompt versions, correct answers, useful clarifications, unsupported claims, failures, latency and token use. Track refusals separately.

**Done when** another developer can repeat the evaluation, trace each answer and reproduce the restart and duplicate-delivery tests.

## Six acceptance cases

These are targets for the full system. See [progress.md](progress.md) for measured results.

| Case | Input and rule | Expected result |
|---|---|---|
| Regional sales | Use transaction details exactly once. West falls from 60 to 40. East stays at 40. | Q2 to Q3 falls from 100 to 80, down 20%. A first-two-months follow-up changes 60 to 65, up 8.33%. Refresh the chart. |
| CRM quality | Trim and lowercase five addresses. Two pairs match and one address is blank. | Flag two duplicate groups involving four rows and one missing address. Keep source IDs. Do not merge records. |
| Invoice reconciliation | Match [invoices](examples/invoices.csv) and [payments](examples/payments.csv). Add partial payments first. | Billed 230 equals matched 120 plus outstanding 110. Show D's unmatched 10 separately. |
| Ticket spikes | Use the preceding seven consecutive days. Exclude the current day. | In [tickets.csv](examples/tickets.csv), 30 equals the limit. Only day nine with 31 qualifies. The original eight-day fixture omits 30, so its alert occurs on day eight. |
| Retention | Four January signups. Two return in February, including one with multiple events. A December signup also returns. | Two of four distinct January users return, or 50%. Use the configured timezone. |
| Targets and actuals | Join by region and month. North has target 100 and actual 90. South has 200 and 150. East has 0 and 5. West has 20 in sales and no target. | South has the largest shortfall at 50, then North at 10. East has undefined percentage attainment. West has no target. |
