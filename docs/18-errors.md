# Phase 7E · Local requests and error handling

27 December 2026

Start a new web chat with [payments.csv](../examples/payments.csv). Ask “Plot count by date as a line chart.” The app should list the missing columns and the available headers. Reply `paid by invoice_id` to draw the payment chart. To plot daily counts instead, start a new chat with [tickets.csv](../examples/tickets.csv) and repeat the original prompt.

## When the app uses a model

The [queue](../src/analyst/services/requests.py) marks supported single-file requests from either channel as local. The [worker](../src/analyst/workers/analysis.py) can claim these jobs without a Gemini key. Docker still inspects the file and runs the calculation.

| Example | Expected result |
| --- | --- |
| What is the sum of the count column? | 131 for tickets.csv. The same format supports mean, median, min, max and nonblank count. Total, average, minimum and maximum also work. |
| Forecast next month | With one table and no selected check, the app asks for a supported replacement. Reply `Median count` for 10. See [scope limits](25-basic-scope.md). |
| Plot count by date as a line chart. | A PNG in input order. Bar charts also work. |
| Group by category, sum the amount column and export the result to Excel. | A grouped table and workbook for a file with both headers. |

The [local planner](../src/analyst/graph/local.py) matches the complete request before the graph reserves a model call. Use exact single-word headers such as `invoice_id`. For a workbook with multiple sheets, reply with the sheet name. The workflow allows one clarification per run. A reply keeps the original files, permissions and verification settings.

Other wording, multi-file requests and conversation follow-ups can use Gemini. For chart and aggregate plans on an original table, the app checks missing columns explicitly named in the question before running the tool. A rejected local calculation never triggers a model retry.

## Diagnose a failed request

Find the run ID in the [result card](../frontend/src/Results.tsx). Look for `plan.local` in the terminal for a local decision. For model plans, [validation](../src/analyst/graph/planning.py) records a bounded reason such as `unknown_input` or `operation_literal_error`. Each `plan.rejected` event includes the run ID and call number. The graph saves the same details in `validation_errors` and sends the reason to the single repair attempt. The diagnostics exclude model replies, raw exception text and row values.

See the [graph tests](../tests/test_graph.py), [queue and API tests](../tests/test_api.py) and [Docker examples](../tests/test_docker_graph.py). The [progress tracker](../progress.md) records verification results.
