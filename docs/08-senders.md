# Phase 6B · Approve email senders

26 December 2026

Suppose two people email the dedicated inbox after setup. Only one sender has approval. If both messages arrive directly and pass authentication, expect `new_messages` to be 2 and `approved_requests` to be 1. Repeating the sync should return zero for both counts.

## Manage the list

Use the [Gmail commands](19-architecture.md#gmail-commands). Run `uv run python -m analyst.gmail.main approve tester@example.org`, substituting the exact approved address. Check `uv run python -m analyst.gmail.main senders`. The next poll checks this list.

To revoke access, run `uv run python -m analyst.gmail.main revoke tester@example.org`. This cancels that sender's pending requests and prevents dispatch of staged or queued work.

The list starts empty in a new database. Google OAuth test users receive no automatic approval. No email or model action can edit the list. Repeating an add preserves the original approval time. Use the exact address. Gmail capitalization is ignored, but dots and plus tags remain distinct. Wildcards, groups and the connected mailbox itself are rejected.

## How a request qualifies

1. [Sync](../src/analyst/gmail/sync.py) discovers an unseen message. An empty list blocks all requests without fetching sender headers.
2. The [Gmail adapter](../src/analyst/gmail/api.py) requests selected [metadata headers](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/get). The [sender check](../src/analyst/gmail/senders.py) requires a single From address, matching Return-Path, and one Authentication-Results header from mx.google.com reporting SPF success for that envelope address and DMARC success for the From domain. It rejects ambiguous identities, mailing lists and common automatic replies. Display names and Reply-To cannot authorize a request.
3. The worker rechecks approval in the database transaction that saves the message and sync position. Gmail's delivery timestamp must be at or after approval. Keep the local clock synchronized. Approval never replays a previously discovered message.
4. The [SQLite migration](../src/analyst/storage/migrations/006_senders.sql) links each pending request to its approval. Revocation removes pending entries. The future email workflow must consume only these entries. Discovery records alone grant no access.

The checks assume direct delivery through Gmail and rely on its [authentication results](https://datatracker.ietf.org/doc/html/rfc8601#section-1.2). They cannot detect a compromised approved account. Relays that rewrite the envelope may be rejected. Forward a spreadsheet in a new message from the approved address.

The local database contains approved addresses and pending sender IDs. OneDrive can sync the default data directory. Protect access to that directory. Blocked messages retain discovery IDs for deduplication. The sync command stores no raw headers or bodies and sends no rejection email. [Intake](09-intake.md) reads only approved requests and stores the extracted question and accepted input files.

Run `uv run --locked python -m pytest -q tests/test_gmail.py` to repeat the [tests](../tests/test_gmail.py). See [progress](../progress.md) for the live check.
