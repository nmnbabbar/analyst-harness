# Phases 7A and 7B · Chat and results

27 December 2026 · [Run locally](../README.md#run-locally)

With [tickets.csv](../examples/tickets.csv), ask “How many tickets did we receive in total?” The expected sum of the count column is **131**. Counting nonblank rows would give nine.

## Follow the request

1. [Start both web processes](17-development.md), open [the workspace](http://127.0.0.1:5173/) and sign in.
2. Drop the CSV into [the composer](../frontend/src/Composer.tsx). Open **Analysis options**, choose **sum** and set the column to **count**. Send the question. Enter submits and Shift+Enter adds a line. A new question requires one to eight CSV or XLSX inputs. The server checks contents and the combined byte limit.
3. [The client](../frontend/src/api.ts) creates a web chat on demand, uploads the files, then submits the question. The session cookie authenticates requests, downloads and event streams. Interrupted streams resume with `Last-Event-ID`. If submission times out, check recent chats before sending again.
4. Reply to a clarification in the same box. The answer keeps the run, files and permissions. A follow-up starts a new run based on the last completed analysis. New attachments replace the previous inputs. Generated code requires explicit permission for each new run.
5. [The result card](../frontend/src/Results.tsx) shows the verified value and supporting evidence. A file badge alone covers file integrity. The calculation badge requires a passing check linked to the displayed artifact. Generated candidates stay unavailable. A passed check also enables an HTML evidence report.
6. Ask “Plot count by date as a line chart and export the daily data to Excel.” [The interactive chart](../frontend/src/Chart.tsx) uses preview data. Switch chart types, hover over points or select another numeric field. Ordinary previews show up to five rows and twelve columns. Long text may be shortened. Checked spike trends use up to 28 days. Download the full PNG or Excel file when the run produces one.

The [Phase 7C sidebar](16-history.md) lists web and Gmail conversations, with search, version history and comparison. Empty uploads are omitted.

## Development and verification

Run FastAPI on port 8000. For live frontend edits, use `npm.cmd --prefix frontend run dev` and open the loopback address Vite prints. React calls FastAPI directly.

~~~powershell
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
uv run --locked python -m pytest tests/test_api.py tests/test_followups.py -q
~~~

See [component tests](../frontend/src/workspace.test.tsx), [session tests](../tests/test_sessions.py) and the [test record](../progress.md).
