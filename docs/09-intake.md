# Phase 6B · Save an approved email request

26 December 2026

Send “How many tickets did we receive in nine days?” in the body of a new email from an [approved sender](08-senders.md) and attach [tickets.csv](../examples/tickets.csv). Expect one pending run with that question and one unchanged CSV. A second intake should create no additional run. Continue with [Phase 6C](10-mail-analysis.md) to run the analysis locally.

## Run locally

Complete the [Desktop setup](07-gmail.md) and establish a baseline before sending the test email. The older metadata grant cannot read attachments. To upgrade or renew consent, use your own downloaded Desktop client path.

~~~powershell
uv run --locked analyst gmail auth "$HOME\Downloads\gmail-client.json" --read
~~~

Select the dedicated account. Google's [read-only scope](https://developers.google.com/workspace/gmail/api/auth/scopes) permits reading the mailbox, including attachments. The application limits content requests to approved messages. It has no permission to send or edit mail. Windows Credential Manager stores the grant. The metadata-only auth command replaces that local grant if you run it again without `--read`.

~~~powershell
uv run --locked analyst gmail ingest
~~~

Use `--watch` for a foreground loop with a 60-second interval. Stop with Ctrl+C. Each pass syncs and handles up to 20 pending messages, including those queued by earlier `gmail sync` commands. The `ready` array lists newly staged run IDs. The `rejected` array lists reasons without disclosing message text or filenames. Neither command calls Gemini.

## Follow the message

1. [Intake](../src/analyst/gmail/intake.py) checks the pending request against the current approval list. It verifies sender metadata again before opening the message. A mismatch stops the content request.
2. [Message parsing](../src/analyst/gmail/message.py) uses one UTF-8 plain-text part, up to 64 KiB. Put the question first. Common English forwarding headers, quoted lines and signature markers end the question. The result must be 1 to 2,000 characters. Unmarked quotes and unfamiliar languages may be indistinguishable from the sender's own text. HTML-only messages, multiple plain-text bodies, embedded emails and unsupported attachments are rejected. Use a regular forward with the spreadsheet attached.
3. The [Gmail client](../src/analyst/gmail/api.py) reads inline data or requests a separate [attachment](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages.attachments/get) under the same message ID. One to eight files may total up to `ANALYST_MAX_ARTIFACT_BYTES` (16 MiB by default). The byte count must match Gmail's declaration.
4. [File checks](../src/analyst/gmail/files.py) require rectangular UTF-8 CSV with unique headers and at least one data row, or an XLSX package with expected workbook entries. The archive check limits expansion to 64 MiB and rejects unsafe paths, common active content and external links. It does not evaluate formulas or establish that a workbook contains valid analysis data. Full table inspection belongs in Docker. A single invalid attachment rejects the whole request.
5. [Artifact storage](../src/analyst/storage/artifacts.py) assigns private IDs, records checksums and commits the pending run and [intake record](../src/analyst/storage/migrations/007_intake.sql) together. Untrusted filenames never become storage paths. A temporary API failure leaves the request queued. Removing approval cancels ready requests. Re-adding the sender does not revive them.

The extracted question, sender and IDs are stored in `var/app.sqlite`. Input bytes go to `var/artifacts/`. OneDrive may sync these locations. Revocation cancels eligibility and retains the stored history and files. Use synthetic data for tests.

## Repeat the checks

Run `uv run --locked python -m pytest -q tests/test_gmail.py tests/test_intake.py` for simulated Gmail responses and real local transactions. The [intake tests](../tests/test_intake.py) include changed senders, interrupted downloads, repeated processing, revocation, quoted text and unsafe attachments. See [progress](../progress.md) for the live test.
