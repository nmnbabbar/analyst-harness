# Phase 6F · Conversations and attachment versions

26 December 2026 · [API guide](12-api.md) · [Run locally](../README.md#run-locally)

**Input** — A CSV with monthly sales of 40 and 60, then a corrected CSV with 40 and 40. Ask for the sum and a bar chart. Follow up with “Update it” and the corrected file.

**Expected output** — The original run keeps its total of 100 and chart. A separate child run shows 80 with a new chart. Downloading the original chart still returns the original bytes.

## Web requests

Use `POST /api/v1/conversations/{cid}/messages` for every turn. Start a conversation with the [ticket example](../README.md#try-the-ticket-example).

| Intent | Request body |
|---|---|
| Answer a pending question on the same run | `{"text":"Use count.","answer_to":"<waiting run UUID>"}` |
| Reuse the parent's selected files | `{"text":"Now plot daily counts.","parent_run_id":"<completed run UUID>"}` |
| Replace the complete set | `{"text":"Update it.","parent_run_id":"<completed run UUID>","attachment_ids":["<new upload UUID>"]}` |
| Start independent work | `{"text":"Count the rows.","attachment_ids":["<upload UUID>"]}` |

Select a completed parent in this conversation. To return to an earlier branch, name that earlier run. A child gets a fresh budget and requires its own `check` or `allow_code` if needed. The run and conversation endpoints expose `parent_run_id` and `input_version`. Version numbers are local to a conversation. A new explicit set receives a new number. Reuse retains the selected version and makes a new verified snapshot.

## Gmail replies

The first request needs attachments. Each subsequent email goes through the normal authentication and approved-sender checks. [Thread matching](../src/analyst/gmail/threads.py) uses the configured mailbox, exact sender and Gmail thread.

- For one pending question, reply with plain text and no attachments. Multiple pending questions are ambiguous and the worker leaves them untouched. Quoted mail is excluded.
- Once a run completes, a text-only follow-up reuses its input set. A replacement covers the entire set. To choose it explicitly, start with “Use the attached file” or “Use the new files” and give the instruction as a statement.
- If the files differ and the choice is unclear, the worker saves both options and asks which to use before calling Gemini. Reply `previous` or `new`. An invalid choice leaves the question open. Input versions remain scoped to this conversation.
- If the latest job is still queued or running, wait for its result before sending the next request. A new thread starts independent work. Revoking approval prevents further use of that sender's old files, including after reapproval.

Manual `stage` polls save an answer for explicit start. A `queue` poll schedules it. A version question appears in `waiting` in the poll response. Use the usual [preview and delivery routes](11-replies.md). The preview's `kind` is `version_question`, `clarification` or `result`. Only the result can attach files. Each kind has its own one-time reservation. Polling and delivery stay off by default.

## What runs

1. [Request submission](../src/analyst/services/requests.py) links each child job to its parent and asks [the follow-up service](../src/analyst/services/followups.py) to record its ordered snapshots. A previous checksum must match before copying bytes.
2. The [worker](../src/analyst/services/analysis.py) supplies only selected inputs and up to four previous requests with their clarifications and answers. The [planner](../src/analyst/graph/planning.py) recalculates from the current files. Historical previews, scripts and provider IDs stay out of the prompt.
3. A clarification resumes the existing checkpoint. A version choice happens before the graph starts and consumes no model calls. [Migration 011](../src/analyst/storage/migrations/011_followups.sql) preserves existing runs and reply records without scheduling them again.

[Conversation tests](../tests/test_followups.py) cover permission changes, replay, file choices and scope. The [Docker test](../tests/test_docker_graph.py) runs the sales example through the API with fixed plans, real calculations and PNG downloads.
