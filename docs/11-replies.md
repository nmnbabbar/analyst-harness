# Phase 6D · Reply privately

26 December 2026

The sender asked how many tickets arrived in nine days. The [checked run](10-mail-analysis.md) produced one answer. The live Gmail reply read “We received 131 tickets across 9 days.” It had one recipient and no attachments.

## Preview one completed run

Call `uv run python -m analyst.gmail.main preview RUN_ID`. The response contains the private recipient, local body, attachment names and outbox status. Previewing does not contact Gmail or reserve a reply.

[Answer composition](../src/analyst/gmail/answers.py) uses saved results. A checked calculation must have passing evidence for the selected rule and matching approved artifact. For daily ticket totals, the date column must contain one distinct consecutive date per row. An unchecked single numeric aggregate carries a notice that it was not independently checked. The worker holds unsupported results for review.

Only verified chart PNGs and exported Excel workbooks from that run are eligible. The worker verifies checksums, uses generated attachment names and limits the total to 16 MiB. Source files, candidate results, model instructions and email text cannot supply additional recipients.

## Enable and send

For a new connection, configure the Desktop client and run `uv run python -m analyst.gmail.main connect send`. This requests read and send scopes together. Keep `ANALYST_GMAIL_SENDING=false` until you intend to send. Set it to `true` and restart to enable delivery.

After reviewing the preview, `uv run python -m analyst.gmail.main send RUN_ID` sends one eligible reply. Use `uv run python -m analyst.gmail.main verify RUN_ID` to inspect its Sent copy. Verification needs read access only.

The [mail adapter](../src/analyst/gmail/replies.py) verifies the mailbox, current approval, original sender and thread. It takes the only To address from the approved request. It ignores Reply-To, CC and BCC. It preserves the original subject, thread ID, References and In-Reply-To according to [Gmail threading rules](https://developers.google.com/workspace/gmail/api/guides/threads).

For automatic delivery, enable `ANALYST_GMAIL_POLLING`, `ANALYST_GMAIL_SENDING` and `ANALYST_GMAIL_AUTO_REPLY` with the correct scopes. Only newly queued requests from the background poller receive the delivery flag. Manual polls, staged runs and imported history never opt in.

## Questions and results

For a [waiting run](13-followups.md), preview returns a version question or a clarification without attachments. The result uses a separate reservation once the run completes. Delivery checks the active turn and requester before sending. The table below applies to each outbound turn.

## Delivery states

The [SQLite outbox](../src/analyst/storage/migrations/009_replies.sql) records a unique reservation per request before contacting Gmail. [Delivery handling](../src/analyst/gmail/outbox.py) rechecks the approval when reserving.

| Status | Meaning |
|---|---|
| `sent` | Gmail returned a provider ID and the expected thread. |
| `verified` | The Sent copy matches the thread, original message, subject, sender and sole recipient. This cannot establish inbox delivery or readership. |
| `already_sent` | A prior send succeeded. No new message was submitted. |
| `uncertain` | A send may have succeeded. Use the verification command to check the original thread. The worker will not resend automatically. |
| `declined` | Gmail explicitly refused the request. After resolving the cause, another explicit send checks Sent before retrying. |

Gmail changed the outgoing Message-ID during the live test. For confirmed submissions the verifier uses Gmail's returned provider ID. If that ID was lost in transit, the worker checks Sent messages in the original thread for the saved reply marker. A missing marker leaves delivery uncertain. [Background reconciliation](14-recovery.md#uncertain-gmail-delivery) can recheck the original turn with read access. This conservative approach can require manual review after interruption.

Repeat the [offline tests](../tests/test_replies.py) with `uv run --locked python -m pytest -q tests/test_replies.py`. They simulate transport failures, changed message IDs, duplicate dispatch, stale approval, recipient manipulation and output attachment checks. See [progress](../progress.md) for the live result.
