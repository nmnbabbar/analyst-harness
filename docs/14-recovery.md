# Phase 6G · Recovery after an interruption

27 December 2026 · [API guide](12-api.md) · [Follow-ups](13-followups.md)

**Example.** A worker totals the ticket column, saves 131 and exits before LangGraph records the completed step. Restart the same server with the same data directory. The existing run should show 131 with one successful calculation attempt. An already submitted Gmail reply must never be sent a second time.

## What to do after a restart

1. Start the [owning process](19-architecture.md) for the affected channel. Keep the original data directory, including both SQLite files and `artifacts/`. A job's five-minute lease can outlive the worker. The graph normally has a three-minute deadline.
2. Look up the original ID with `GET /api/v1/analyses/{run}`. Follow `/events` for `recovery.checkpoint`, `recovery.queued` or a terminal state. Submitting a new question would create a separate run.
3. For a waiting job, read `/results` and [answer the existing question](13-followups.md). For a completed job, use the original result and download endpoints. Jobs that need Gemini wait for a configured key.
4. For `interrupted`, read the `error` field. Inspect the attempt and checkpoint before deciding whether to submit fresh work. The worker does not automatically retry an operation with an unknown outcome.

| Evidence at lease expiry | Action |
|---|---|
| Job claimed, graph never started | Return to the queue |
| Run already committed as completed or failed | Restore that status without invoking the graph |
| Valid checkpoint with safe remaining work | Continue the original thread from the saved step and budget |
| Inspection, calculation or check committed just before the crash | Check the saved IDs and bytes and reuse the existing result |
| Attempt still running in SQLite | Close the attempt with `interrupted` and stop the job with `unfinished_attempt` |
| Model call dispatched with no saved outcome | Stop for review with `recovery_needs_review` |
| Missing, inconsistent or unreadable checkpoint after work started | Stop for review. A failed checkpoint read reports `invalid_checkpoint`. |

## Where the decisions happen

[Migration 012](../src/analyst/storage/migrations/012_recovery.sql) adds durable records for model dispatch, Docker reservations and mail delivery leases. [Recovery](../src/analyst/workers/recovery.py) reconciles expired claims at startup and during worker polling. [The graph session](../src/analyst/graph/session.py) resumes the same checkpoint, including any saved human answer. Normal sender approval and input checks still apply.

[Attempt reuse](../src/analyst/sandbox/reuse.py) checks the run, ordered inputs, saved program and result. A candidate stays quarantined. A [saved check](../src/analyst/checks/verify.py) must refer to the same candidate, source, attempt, rule and version. A rejected check remains rejected. Missing or modified files block publication.

[Container cleanup](../src/analyst/sandbox/containers.py) runs once a minute. A container needs a reservation in this database and a matching random label and name in Docker. Removal uses its full container ID. An active job is protected by its lease. Cancelled jobs get a grace period. Older, untracked containers are left alone.

## Uncertain Gmail delivery

Automatic delivery retains the original opt-in while a worker holds a five-minute delivery lease. Each turn has its own [outbox reservation](../src/analyst/gmail/outbox.py). An existing Sent record prevents another submission. A crash after reservation but before Google accepts the message can leave it unsent. Review uncertain delivery before taking any further action.

With Gmail polling or automatic sending enabled, the [Gmail runtime](../src/analyst/gmail/runtime.py) checks due uncertain replies with read access. A new reservation has a one-minute grace period. Unresolved checks are spaced at least fifteen minutes apart. The [mail adapter](../src/analyst/gmail/replies.py) checks the original thread, reply marker, parent message, subject, sender and sole recipient. No match or an ambiguous match leaves delivery uncertain. Revoked senders are excluded. With background Gmail disabled, use the [manual verification command](11-replies.md) for the current turn.

## Verification

[Crash tests](../tests/test_recovery.py) stop a separate [worker process](../tests/crash_worker.py) at transaction boundaries. Gmail tests use synthetic Sent copies. The Docker suite also checks [container ownership](../tests/test_docker.py) and [a committed independent check](../tests/test_docker_checks.py). See the [test history](../progress.md) for measured results.
