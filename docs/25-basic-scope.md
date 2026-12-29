# Phase 10D · Basic calculations and scope limits

28 December 2026 · [Live results](../evaluations/live-results.md) · [Controlled benchmark](../evaluations/results.md)

Attach [tickets.csv](../examples/tickets.csv). Ask `Median count` and select the independent median check for `count`. Expect 10 with zero model calls. The [aggregate tool](../runner/recipes/tables.py) uses pandas. A [separate checker](../runner/recipes/validation.py) recomputes the median from nonblank values using decimal arithmetic. The middle two values of 1, 4, 5 and 10 give 4.5.

## What happens outside scope

Ask `Forecast next month` in a new conversation with one table. The [local planner](../src/analyst/graph/local.py) recognizes direct forecast requests and common requests for outside sources. Other wording can go to Gemini. The [planner](../src/analyst/graph/planning.py) can signal that the request is unsupported. The [workflow](../src/analyst/graph/nodes.py) also catches common requests for a new upload during a text-only clarification.

The app offers one opportunity to ask for a supported calculation or chart. Reply `Median count` to calculate the historical median. The new request appears in the accepted plan. The system never treats this number as a forecast. The replacement must match a local prompt and uses no additional model call. A second unsupported request stops. An existing check, multiple inputs or sheets, previous output or a used clarification prevents this switch. Start a new request in those cases.

Use exact single-word headers with the [local prompts](18-errors.md). Wording outside the local patterns still depends on model availability and judgment. The independent check remains optional. Grouped summaries and reconciliation have no independent calculation check.

## Live test history

- [Initial run](../evaluations/live-initial.md) verified the ticket sum, then encountered a provider outage on an online-news request. That wording now takes the local path.
- [Second run](../evaluations/live-clarification.md) handled the news request locally. Gemini asked for a new employee file in a text-only turn. The planner and fallback now address that case.
- [Interrupted run](../evaluations/live-interrupted.md) recorded a 49-minute gap during file inspection and a model availability error.
- [Final run](../evaluations/live-results.md) passed all three scenarios. Two used live Gemini, one stayed local. The test used Docker with synthetic data. It did not poll or send Gmail. The sample is too small to estimate general accuracy.

## Repeat the live checks

Build the current runner and configure Gemini as in the [setup guide](../README.md). This explicit test uses API quota. It writes the latest Markdown report and retains per-batch results under `var/evaluations`.

~~~powershell
$env:ANALYST_LIVE_BASICS = "1"
try {
    uv run --locked python -m pytest tests/live_basics.py -q
} finally {
    Remove-Item Env:ANALYST_LIVE_BASICS
}
~~~

Use the batch ID in the report with the [replay instructions](23-benchmark.md).
