# Phase 7F · Three processes for one operator

27 December 2026 · [Startup](../README.md#start-the-web-app) · [Web API](12-api.md)

Upload [tickets.csv](../examples/tickets.csv) and ask “What is the sum of the count column?” Expect 131. An approved Gmail sender can request the same calculation while the web app is stopped. Both paths use the same analysis logic.

~~~text
React :5173 ── HTTP and SSE ──> FastAPI :8000 + web worker
                                         │
                               shared Python library
                               SQLite and artifacts
                                         │
Google Gmail API <── OAuth ───> Gmail process + mail worker
~~~

## Ownership

- [React](../frontend/src/main.tsx) owns the UI and login form. It has no Python dependency.
- [FastAPI](../src/analyst/api/main.py) accepts web submissions, publishes progress and reads saved history for both channels. Web writes require a web conversation. An operator token cannot answer a Gmail clarification through the API.
- [Gmail](../src/analyst/gmail/main.py) owns Google consent, sender approvals, intake, execution and optional delivery. Stop the Gmail process to stop background mail operations. Existing saved mail stays visible in React.
- Each Python process imports the same [analysis service](../src/analyst/services/analysis.py). Run both from the repository root with the same `ANALYST_DATA_DIR`. The shared directory contains `app.sqlite`, `checkpoints.sqlite`, uploads and artifacts. No data conversion is needed.

## Gmail commands

Run `uv run --locked python -m analyst.gmail.main` to process queued jobs continuously. Add one command below for a single operation. Replace placeholders with actual values. Run only one continuous worker per channel. Keep the worker running to process jobs queued by a manual command.

| Command | Effect |
| --- | --- |
| `--help` | List commands without opening a mailbox |
| `connect metadata`, `connect read`, `connect send` | Request discovery, attachment reading or reading plus sending through Desktop OAuth |
| `status` | Verify the configured Google connection and inspect access |
| `senders`, `approve ADDRESS`, `revoke ADDRESS` | Manage the local allowlist for the configured mailbox |
| `poll sync` | Discover incoming message IDs. The first sync establishes a baseline. |
| `poll stage` | Save approved attachments for manual review |
| `poll queue` | Queue approved requests without scheduling delivery |
| `start RUN_ID --check sum --column count` | Queue a staged run with an optional independent calculation check |
| `preview RUN_ID` | Show the proposed private response locally |
| `send RUN_ID` | Send one approved response when sending is enabled |
| `verify RUN_ID` | Check Sent for an existing reply without resending |

Polling, sending and automatic replies are off by default. Set `ANALYST_GMAIL_POLLING=true` for background intake after [read consent](09-intake.md). Review [reply safeguards](11-replies.md) before enabling delivery. A queued request that needs Gemini waits when the key is absent.

## Concurrency and recovery

One web analysis and one Gmail analysis can run at the same time. Each channel queues additional jobs. The [claim transaction](../src/analyst/workers/analysis.py) checks channel and mailbox before assigning a five-minute lease. Web jobs have a null mailbox. Mail jobs require the configured mailbox. [Recovery](../src/analyst/workers/recovery.py) and [container cleanup](../src/analyst/sandbox/containers.py) use the same scope. A restart can resume a safe checkpoint. The system holds uncertain model calls and calculations for review. Mail delivery uses a separate reservation and checks Sent after an uncertain response.

The [concurrency test](../tests/test_api.py) synchronizes two simulated model calls to prove overlap. The [Docker test](../tests/test_docker_graph.py) launches the Gmail entry point with synthetic intake and checks the sum without a web server or Gemini. Neither test measures production capacity.

## Scaling decisions

This is a single-operator application. The two Python processes share storage, deployment versions, CPU, disk and provider quotas. Each container has its own resource limits. There is no global quota manager. SQLite serializes writes. Each active progress stream polls storage every 250 ms.

| Signal | Next change | Why |
| --- | --- | --- |
| A second independent user needs access | Add identities and enforce ownership on every conversation, run and file | A shared operator token cannot isolate users. |
| Sustained queue delays | Measure queue age, task duration, CPU and provider limits. Move execution to bounded worker pools. | Extra API replicas alone do not address analysis throughput. |
| Database lock contention or multiple hosts | Move jobs and records to PostgreSQL, use shared checkpoint storage and move files to object storage. | Local paths and SQLite files tie the current workers to one host. |
| High progress polling cost | Add event notifications and retain durable replay by event ID. | Clients can reconnect without losing progress. |
| Need for a separate broker | Publish through a transactional outbox and deduplicate by run ID. | A database commit and a broker publish can fail independently. |

Benchmark each change before adding more infrastructure. Track queue wait, P95 completion time, throughput, failures, duplicate attempts and model calls per successful run. No multi-user capacity is claimed.
