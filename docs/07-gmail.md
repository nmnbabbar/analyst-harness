# Phase 6A · Discover new Gmail messages

26 December 2026

Start with a dedicated inbox that already contains a welcome email. The first sync should find **zero** requests. After that sync, send one test email from another account. The next sync should find **one** message and a repeat should find **zero**, assuming no other arrivals.

Discovery saves untrusted IDs. It cannot send, change read status, download attachments or start an analysis. Automated mail can appear in the count. [Phase 6B](08-senders.md) adds a separate count of approved requests.

## 1. Create the Desktop client

1. Create or choose a [Google Cloud project](https://console.cloud.google.com/) and enable the [Gmail API](https://console.cloud.google.com/apis/library/gmail.googleapis.com) in that project.
2. In [Google Auth Platform](https://console.cloud.google.com/auth/overview), set the app name to AnalystHarness and fill in the support and contact email fields. Choose **External** for this personal account. Leave the app in **Testing**.
3. Under **Audience**, add `analyst.harness@gmail.com` as a test user. Under **Data Access**, select only [Gmail metadata](https://developers.google.com/workspace/gmail/api/auth/scopes) (`https://www.googleapis.com/auth/gmail.metadata`).
4. In **Clients**, choose **Create client** and **Desktop app**. Download the JSON to a private location outside the repository and OneDrive. The example assumes you named it `gmail-client.json` in Downloads. Keep the file private.

See Google's [Gmail Python quickstart](https://developers.google.com/workspace/gmail/api/quickstart/python) for the console steps. Use our commands below for the actual connection.

## 2. Authorize and establish the starting point

From PowerShell in the repository, run

~~~powershell
uv sync --locked
uv run --locked analyst gmail auth "$HOME\Downloads\gmail-client.json"
~~~

Choose `analyst.harness@gmail.com` in the browser. Check that this is your app and that it only asks for metadata. Finish within three minutes. Wait for `{"authorized": true}` in PowerShell. The browser callback alone does not confirm the account.

[Authorization](../src/analyst/gmail/auth.py) uses a loopback callback and PKCE. The [command](../src/analyst/gmail/commands.py) verifies the profile against `ANALYST_GMAIL_MAILBOX` before saving the refresh token and client credentials in Windows Credential Manager. The default address is already configured. Google [treats dots as equivalent for personal Gmail addresses](https://support.google.com/mail/answer/7436150?hl=en).

~~~powershell
uv run --locked analyst gmail sync
~~~

Expect `{"mode": "baseline", "new_messages": 0, "approved_requests": 0}` on a new database. The [sync function](../src/analyst/gmail/sync.py) saves the current Gmail history ID without listing existing mail. The starting point is this sync, not the time you gave consent.

## 3. Check one delivery

Send a synthetic message from another account and wait until it reaches the inbox. Run the sync command twice. Expect counts of 1 and 0 in incremental mode. To keep checking in the foreground, run

~~~powershell
uv run --locked analyst gmail sync --watch
~~~

Use one worker. Stop with Ctrl+C. Restart the same command to resume. It sleeps for 60 seconds after success. Connection failures, HTTP 429 and server errors increase the delay up to 15 minutes. Keep the computer awake for regular polling.

The live test on 26 December 2026 produced the expected counts of 0, 1 and 0. SQLite held one message in one thread after the repeat. The worker stopped after the test.

## 4. Check failures and restarts

- If the browser shows **403 access_denied** and says only developer-approved testers can use the app, check the project that issued the Desktop client. In [Google Auth Platform → Audience](https://console.cloud.google.com/auth/audience), find **Test users**, add the mailbox and save. Confirm it appears in the list. Leave the app in Testing. Close the failed tab and start a fresh `gmail auth` attempt. See [Google's consent setup](https://developers.google.com/workspace/guides/configure-oauth-consent).
- `gmail.wrong_account` means the signed-in address differs from the configured mailbox. Repeat authorization with the dedicated account.
- `gmail.auth_required` means the worker needs a new authorization. [Google's Testing mode](https://support.google.com/cloud/answer/15549945?hl=en) expires this grant after seven days. Repeat the auth command. The database retains your sync position.
- `gmail.access_denied` means you should check API enablement, the test user and the granted scope.

The [API adapter](../src/analyst/gmail/api.py) reads all [history pages](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.history/list). The [migration](../src/analyst/storage/migrations/005_gmail.sql) gives each message a unique key of `(mailbox, message_id)`. The worker commits IDs and the next history position together in `var/app.sqlite`. OneDrive may sync that file. It contains mailbox, message and thread identifiers and timestamps. No email text or OAuth credentials go into those tables.

When Gmail expires history, the worker scans current inbox metadata and compares Gmail's internal delivery time to the local first-sync time. Keep the Windows clock synchronized. A message removed from the inbox before this recovery scan may be missed. Ordinary restarts use the saved history position.

Run `uv run --locked python -m pytest -q tests/test_gmail.py` to repeat the [offline tests](../tests/test_gmail.py). They use real SQLite transactions and simulate Google responses, browser consent and the credential vault. See [progress](../progress.md) for live verification status.
