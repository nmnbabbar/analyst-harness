# Phase 7C · History and comparison

27 December 2026 · [Start the workspace](../README.md#run-locally)

Use two CSVs with a single column named `amount`. Put 40 and 60 on separate rows in the first file, then 40 and 40 in its revision. The expected totals are **100** and **80**.

1. In a new web chat, attach the first CSV and ask “What is the total amount?” Choose **sum** and enter **amount** under **Analysis options** for independent verification.
2. When the result is complete, attach the revised CSV and ask “Recalculate the total amount.” Repeat the check if desired. The second run gets version 2. A follow-up without new files keeps the parent’s version.
3. Search for “recalculate” in the sidebar. Open the match to jump to the follow-up. Use **All**, **Web** or **Gmail** to narrow the list. The search covers saved messages, including clarifications, and excludes file contents.
4. Open **Compare**. The selectors show completed runs from this conversation. Review 100 beside 80. Each result retains its own evidence, charts and downloads. Selecting another run only reads saved results. The view does not infer whether two calculations are equivalent.
5. Open **Files** and choose **Use version 1**. This selects the latest completed analysis for that version. Use **Follow up on** to choose a specific earlier analysis. Leave the attachments empty to reuse the chosen files. Adding files replaces the entire set for the next run.

Gmail conversations are read-only. Reply to clarification and file-choice questions in the original email thread. Opening a conversation does not start staged work, poll Gmail or send a reply.

## Implementation

The [sidebar](../frontend/src/Sidebar.tsx) sends an authenticated `POST /api/v1/conversations/search` with a JSON body such as `{"text":"recalculate","channel":"web"}`. Text stays out of URLs. An empty object lists both channels. [History queries](../src/analyst/services/history.py) match literal text case-insensitively and return one hit per conversation, newest activity first. Pass the returned `before` value with the same filters to fetch the next 20 conversations. A null cursor ends the list.

The [workspace](../frontend/src/Workspace.tsx) reads messages and versions together. [Files](../frontend/src/Versions.tsx) shows the ordered file types and byte sizes from the original snapshot of each version. Original filenames are not stored. Gmail options awaiting a choice can appear as unselected. Only completed web runs can supply a parent for a new web request.

[Compare](../frontend/src/Compare.tsx) reuses the [results view](../frontend/src/Results.tsx) for both analyses. No new database migration, model request or worker job is needed.

## Verification

Run `npm.cmd --prefix frontend test` and `npm.cmd --prefix frontend run build`, then `uv run --locked python -m pytest tests/test_api.py tests/test_followups.py -q`. The [UI tests](../frontend/src/history.test.tsx) simulate HTTP responses. [Backend tests](../tests/test_followups.py) exercise real SQLite history with synthetic mail and fixed model responses.
