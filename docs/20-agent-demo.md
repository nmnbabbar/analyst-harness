# Phase 8 · Three agent demos

28 December 2026 · [Back to the guide](README.md)

## 1. Plot a chart without Gemini

Attach [tickets.csv](../examples/tickets.csv) and ask “Plot count by date as a line chart.” Expect nine points with date on the horizontal axis and count on the vertical axis. The [local planner](../src/analyst/graph/local.py) selects the chart tool. Docker inspects the file and renders the chart. The model call count stays at zero.

Repeat with [payments.csv](../examples/payments.csv). The app should ask for the missing columns. Reply “paid by invoice_id” to plot the available columns without a model call.

## 2. Catch a wrong answer and repair the script

Attach tickets.csv. Allow code generation and select the independent spike check. Ask “Flag daily tickets above three times the preceding seven-day median. Export the checked table.” Only January 9 qualifies. January 8 has 30 tickets, exactly the threshold.

The [fixed model](../examples/phase5.py) deliberately uses `>=` first. A live model can get the answer right on its first attempt. Use the automated demo below when you need a repeatable failure.

1. LangGraph validates a plan to run Python and then export the checked table.
2. Docker runs the generated script offline. The independent check rejects the extra alert.
3. [The repair function](../src/analyst/graph/nodes.py) returns `"ready" if retry_script else "planning"`. This keeps the validated plan and input bindings for a failed script.
4. [The router](../src/analyst/graph/build.py) reserves one code call. The model receives the task, file schema and a short error code. It receives no rows or raw traceback.
5. A fresh container runs the corrected script. A separate check must pass before the Excel export. This path uses three model calls. A prior clarification can use the fourth.

The same one-repair limit applies to execution errors. A second failure stops the run. [The results view](../frontend/src/Results.tsx) explains the failure and shows the run ID. A script without an independent check produces a candidate that stays unavailable for download.

## 3. Follow a Gmail request into the workspace

The [automatic reply test](../tests/test_replies.py) simulates an approved sender, Gmail transport, model and sandbox. The attachment contains counts of 100 and 31. Verify one reply with 131 in the original thread, the same result through the history API and a blocked web follow-up.

The [standalone process test](../tests/test_docker_graph.py) separately runs the Gmail service with synthetic intake, real Docker and no web server. It sums 10 and 31 locally. Neither test sends real email.

## Repeat the demos

Start Docker Desktop in Linux mode. Run these commands from the project root in a new PowerShell terminal. The tests use temporary storage and fixed model replies.

~~~powershell
docker build -t analyst-sandbox:phase5 ./runner
$env:ANALYST_TEST_DOCKER = "1"
uv run --locked --with-requirements runner/requirements.txt python -m pytest -q `
  tests/test_docker_graph.py::test_local_chart_and_clarification `
  tests/test_docker_checks.py::test_reject_repair_then_export `
  tests/test_docker_checks.py::test_second_wrong_answer_blocks_chart `
  tests/test_docker_graph.py::test_python_execution_retries_only_code `
  tests/test_docker.py::test_isolation `
  tests/test_docker_graph.py::test_standalone_gmail_process `
  tests/test_replies.py::test_process_opt_in_reply
~~~

See [progress.md](../progress.md) for test results. These tests measure workflow behavior. Live model accuracy and Gmail OAuth require separate checks.
