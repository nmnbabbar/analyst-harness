# AnalystHarness · Project plan

28 December 2026 · [Progress and test results](progress.md) · [Coding guide](agent.md) · [Walkthroughs](docs/README.md)

AnalystHarness answers questions using only attached CSV and XLSX files. The product has two channels, approved Gmail requests and a local web client. The web API and Gmail service each run one worker. They share an analysis library and one local data directory. External database connectors are out of scope.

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
| [6A–D · Gmail](docs/07-gmail.md) | New authenticated mail from an approved sender | Scoped attachments, analysis and optional private threaded delivery |
| [6E · Application](docs/12-api.md) | Web upload or approved email | Durable job, progress events, saved results and verified downloads |
| [6F · Conversations](docs/13-followups.md) | A clarification, follow-up or replacement file | Resume a pending run or create a child with its own snapshots and budget |
| [6G · Recovery](docs/14-recovery.md) | Expired claims, saved attempts and uncertain delivery | Continue safe work, reconcile Sent and stop ambiguous executions for review |

### How the parts fit together

~~~text
FastAPI web request or approved Gmail intake
    -> Verify ownership and save the input version
    -> Commit conversation, message and job in SQLite
    -> Claim one queued job and publish progress events
    -> Inspect in Docker
    -> Use a local plan when supported, otherwise ask Gemini
    -> Check tool names, inputs, arguments and limits
    -> Execute one step per container
    -> For a checked run, verify the proposed calculation in a fresh container
       -> Wrong answer: one repair, then recheck or stop
       -> Insufficient coverage: withhold the conclusion
       -> Pass: save a separate table for charts and exports
    -> Render a requested report from checked facts
    -> Reserve and send a private reply when enabled
~~~

The graph controls order. The registry controls allowed tools. Storage maps file IDs to saved copies. Docker stages only the required inputs. Keep credentials, raw mail and data rows out of prompts. Keep API clients, scripts and workbook bytes out of checkpoints.

Use one worker per channel. Keep the application records in `var/app.sqlite`, LangGraph checkpoints in `var/checkpoints.sqlite` and saved files in `var/artifacts/`. A run owns the question and input versions. Each attempt gets a separate workspace. Each independent check links a source, attempt, candidate, rule version and verdict.

Each run allows four model calls, one clarification, one repair and six successful steps. Each graph invocation has a three-minute deadline. Each container runs offline with one CPU, 1 GiB of RAM, a 64-process limit and up to 30 seconds of execution time.

### Current verification limits

The caller must supply a `check` object for an independent calculation check. The current rules cover one whole-column sum, count, mean, median, minimum or maximum and the seven-day ticket rule. Only checked calculations can produce an evidence report. Ordinary tools still check file structure. Grouped calculations, reconciliation, joins and new script rules need independent references before their conclusions can enter a checked report. Keep the tool set small and [offer a supported replacement](docs/25-basic-scope.md) when the request exceeds scope.

### 7 · User-facing web app

- **7A** Build a React conversation view for attaching files, asking a question and answering clarifications using the existing API.
- **7B** Stream progress, render tables and charts, and offer reports and verified downloads.
- **7C** Search web and Gmail conversations, inspect input versions, branch from completed web analyses and compare saved results side by side. Gmail history stays read-only in the workspace.
- **7D** Keep a seven-day local session. Phase 7F replaces the original combined launcher.
- **7E** [Handle single-file starter prompts locally](docs/18-errors.md) without calling Gemini, including clarification and failure paths. When requested columns are missing, name them, list available columns and ask which to use or suggest uploading a different file. For other planning failures, show a plain-language next step and run ID. Record a sanitized validation reason for each attempt by run ID. Keep raw model replies, row data and secrets out of diagnostics.
- **7F** [Separate the processes](docs/19-architecture.md). React uses credentialed HTTP and SSE. FastAPI owns web jobs. The Gmail service owns OAuth, intake, mail jobs and private replies. Both share read history. Only the owning channel can resume, recover or clean up its work.

**Done when** someone can demonstrate and test the ticket example in a browser without sending email or using the API explorer. Test “Plot count by date as a line chart.” with both files separately. With [payments.csv](examples/payments.csv), the app should explain that `date` and `count` are missing, offer `invoice_id` and `paid` for clarification and wait for a reply. With [tickets.csv](examples/tickets.csv), it should draw the chart. A malformed plan that fails twice should leave two traceable reasons and show a recovery message instead of `invalid_plan`.

## Portfolio roadmap

The goal is to demonstrate AI engineering in a single-user data analyst. Focus on tool selection, agent decisions, generated Python, sandbox execution, recovery and Gmail integration. Defer advanced analytics and multi-user deployment.

| Phase | Objective |
|---|---|
| 8 | Complete core agent capabilities |
| 9 | Visual agent trace |
| 10 | Evaluation and benchmarking |
| 11 | Portfolio and interview preparation |

### 8 · Complete core agent capabilities

Audit the existing workflow and fix gaps in three demos. Keep the single-user architecture and existing tool set.

1. **Local routing.** Upload [tickets.csv](examples/tickets.csv) and ask “Plot count by date as a line chart.” Use a built-in tool and zero model calls.
2. **Dynamic tool writing.** Enable code generation and request a calculation that no built-in tool supports. Show how the agent plans the work, generates Python, runs it in offline Docker and checks the result independently. Use a controlled failure to demonstrate automatic recovery within the repair limit.
3. **Gmail integration.** Process an attachment from an approved sender, reply in the same thread and show the result in read-only web history. Use a simulated mailbox for repeatable demos and label simulated steps.

**Done when** all three demos are repeatable and a failed repair stops with a useful explanation.

### 9 · Visual agent trace

**9A · Complete.** The workspace records and displays live and saved execution events for web and Gmail runs.

**9B · Trace Explorer · Complete.** Open **View Trace** on a dedicated `/trace/{run_id}` page. Keep the request and run summary visible. Show the actual steps in order on the left and inspect one step on the right. Stack the panels on small screens. Support previous and next steps, direct links, refresh and a return to the conversation. See the [walkthrough](docs/observability/README.md).

1. **9B.1 · Read-only data.** Reuse SQLite, checkpoints, artifacts and the event stream. Link events to attempts. Never guess which script ran when a link is ambiguous.
2. **9B.2 · Navigation.** Replace the popup with a responsive page. Use short sentences based on saved facts. Hide stages that did not occur.
3. **9B.3 · Understand and decide.** Show the question, file schema, routing reason, permissions, accepted plan, tool arguments and recorded validation failures. Collapse technical JSON by default.
4. **9B.4 · Execute.** Show the stored Python or SQL with syntax highlighting and line numbers. Distinguish configured sandbox limits from measured execution time.
5. **9B.5 · Verify and repair.** Show the rule, verdict and available evidence. Compare original and replacement scripts when both are available.
6. **9B.6 · Deliver.** Link the approved result to the producing step. Reuse existing previews and downloads. Show recorded Gmail delivery and test both channels.

#### Example — Custom analysis

~~~text
📥 Request received
 │
✅ Inspect dataset
 │
🔀 Route request
 │
🧠 LLM planning
 │
📝 Generate Python
 │
🐳 Docker execution
 │
❌ Verification failed
 │
🧠 Repair generated code
 │
🐳 Docker execution
 │
✅ Verification passed
 │
📊 Result delivered
~~~

#### Trace details

| Information | Display |
|---|---|
| Execution status | Running, succeeded or failed |
| Duration | Time per step and total elapsed time |
| Tool selection | Tool name and recorded routing reason |
| LLM usage | Actual number of calls, including zero for local runs |
| Sandbox | Execution outcome |
| Recovery | Sanitized failure reason, retry and outcome |
| Verification | Check and verdict, distinguishing file validation from independent calculation checks |

#### Design constraints

- Update live during execution and reopen saved web and Gmail traces from history.
- Reuse existing progress events and storage. Add only missing structured events. Keep tracing within the existing services.
- Mark missing measurements as unavailable. Keep raw prompts, provider responses, private reasoning, raw mail, file rows and secrets out of events. Use the authenticated workspace for the question, accepted plan, read-only source and approved previews.
- Add no new service, database or model call. Defer token and cost tracking, resource monitoring, raw container logs and new verification algorithms.
- Keep the view read-only. Opening a trace must never run code, call a model or send mail.

**Done when** an interviewer can identify a zero-call chart, inspect a plan and generated code, compare two scripts after a failed check, follow the recheck to an approved output and inspect a Gmail run after refresh without opening logs or LangSmith.

### 10 · Evaluation and benchmarking

Run 10–15 cases across the three demos, including missing columns, disabled code generation and failed repairs. Measure task success rate, tool selection accuracy, LLM calls, available token usage, execution latency and error recovery rate. Separate simulated and live results.

**Done when** another developer can repeat the evaluation and inspect a trace for each outcome.

### 11 · Portfolio and interview preparation

Prepare a technical README, architecture diagram, demo datasets, short video and measured results. Include a walkthrough of the three demos. Explain design decisions, trade-offs, limitations and a future scaling path.

**Done when** a reviewer can follow all three demos and explain when the agent uses a model and how execution is contained.

## Optional analysis examples

These examples are outside the portfolio acceptance criteria. See [progress.md](progress.md) for measured results.

| Case | Input and rule | Expected result |
|---|---|---|
| Regional sales | Use transaction details exactly once. West falls from 60 to 40. East stays at 40. | Q2 to Q3 falls from 100 to 80, down 20%. A first-two-months follow-up changes 60 to 65, up 8.33%. Refresh the chart. |
| CRM quality | Trim and lowercase five addresses. Two pairs match and one address is blank. | Flag two duplicate groups involving four rows and one missing address. Keep source IDs. Do not merge records. |
| Invoice reconciliation | Match [invoices](examples/invoices.csv) and [payments](examples/payments.csv). Add partial payments first. | Billed 230 equals matched 120 plus outstanding 110. Show D's unmatched 10 separately. |
| Ticket spikes | Use the preceding seven consecutive days. Exclude the current day. | In [tickets.csv](examples/tickets.csv), 30 equals the limit. Only day nine with 31 qualifies. The original eight-day fixture omits 30, so its alert occurs on day eight. |
| Retention | Use attached signup and activity CSVs. Four January signups. Two return in February, including one with multiple events. A December signup also returns. | Two of four distinct January users return, or 50%. Use the configured timezone. |
| Targets and actuals | Join attached targets and actuals by region and month. North has target 100 and actual 90. South has 200 and 150. East has 0 and 5. West has 20 in sales and no target. | South has the largest shortfall at 50, then North at 10. East has undefined percentage attainment. West has no target. |
