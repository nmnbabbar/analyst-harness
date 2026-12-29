# Phase 4 · How does Gemini choose the tools?

25 December 2026 · [Back to the guide](README.md)

Open [tickets.csv](../examples/tickets.csv). Each row gives the number of tickets for one day.

In [Phase 3](04-tools.md), you selected `aggregate`, `column=count` and `operation=sum`. Then you gave the result to `export_excel`.

In Phase 4, you can give the agent one instruction.

> Sum the count column to find total tickets over all days, then export that total to Excel.

**Input** — Your instruction and the CSV file.

**Output** — [An Excel workbook](../var/phase4-demo/tickets.xlsx) with `sum_count` in cell A1 and **131** in cell A2.

How did we get from one instruction to that file? Open [graph/build.py](../src/analyst/graph/build.py) for the routing rules and [graph/nodes.py](../src/analyst/graph/nodes.py) for each step.

~~~text
inspect     What columns does the file have?
plan        Which tools do we need?
prepare     Give aggregate the original CSV.
execute     Add the nine counts. Save the one-row table.
prepare     Give export_excel the one-row table.
execute     Write the Excel workbook.
~~~

**Gemini chose the tools in one call.** LangGraph controlled the order. Docker ran three jobs. The first inspected the file. The other two ran the plan.

## 1. You give the agent a question and a file

[Start the local API](../README.md#run-locally) and submit the ticket example. [The message endpoint](../src/analyst/api/conversations.py) validates the question and model configuration. [The request service](../src/analyst/services/requests.py) creates a run with snapshots and a queued job. The worker calls [analysis.execute](../src/analyst/services/analysis.py) to build the initial graph state.

Gemini receives the question, relevant clarification, file schema and tool information. Keep secrets out of sheet names, column headers and questions.

**Output** — One run ID and a saved copy of the CSV. The agent calls this copy `data0`. If you supply a second file, it gets the name `data1`.

## 2. The agent checks what is in the file

**Input** — The saved CSV. The first row contains `date,count`.

In [nodes.py](../src/analyst/graph/nodes.py), find `Workflow.inspect()`. It runs `inspect_file` before it asks Gemini for a plan.

We changed three files so a long column name cannot get cut short in the plan.

| File | What changed |
|---|---|
| [runner/recipes/inputs.py](../runner/recipes/inputs.py) | `inspect_sheets()` collects the sheet name, row count and complete column names. |
| [runner/recipes/__init__.py](../runner/recipes/__init__.py) | `summary()` puts this list in a separate field called `sheets`. The screen preview can still shorten long text. |
| [tools/results.py](../src/analyst/tools/results.py) | The new `Sheet` class checks the fields when the result comes back from Docker. |

**Output** — This is the part of the request that describes the file.

~~~json
{
  "data0": {
    "type": "csv",
    "sheets": [
      {"sheet": "data", "rows": 9, "columns": ["date", "count"]}
    ]
  }
}
~~~

Gemini can now select the `count` column. The nine daily values stay on your computer. Keep private information out of questions, replies, sheet names and column names. These can reach Gemini.

## 3. Gemini proposes a plan

**Input** — Your instruction, the file description above and a list of allowed tools.

Open [graph/planning.py](../src/analyst/graph/planning.py). The function `catalog()` gets the tools from [registry.py](../src/analyst/tools/registry.py). The function `plan_context()` puts the request together.

Look at the instructions in `PLAN`. We gave Gemini a hint for this example.

> Prefer built-ins. For total tickets in a daily count column, sum count, do not count rows.

There are **9** filled cells. The values in those cells add up to **131**. This hint explains why the ticket example alone cannot show how well the agent handles a new question.

Now find these lines in `Workflow.plan()` in [nodes.py](../src/analyst/graph/nodes.py).

~~~python
context, schema = planning.plan_context(state)
try:
    data = await self.model.generate(planning.PLAN, context, schema)
~~~

Why are there two files in the [models folder](../src/analyst/models/) for this call?

- [base.py](../src/analyst/models/base.py) defines what `generate()` accepts and returns. The tests can supply a fixed reply.
- [gemini.py](../src/analyst/models/gemini.py) uses LangChain's `ChatGoogleGenerativeAI.with_structured_output()` for plans and generated scripts. It checks the finish reason and translates provider failures into short error codes.

The model proposes a whole plan in one call. LangGraph validates every step before preparing the first job. A separate agent loop would let the model choose actions between steps and would require another call budget. The graph already owns clarification, repair and resumption.

**Output** — We saw these two steps in the live run. The names in your run can differ.

| Step | Input | Tool and settings | Output name |
|---|---|---|---|
| 1 | `data0` | `aggregate` with `column=count` and `operation=sum` | `sum_data` |
| 2 | `sum_data` | `export_excel` | `total_tickets_excel` |

Read the first row from left to right. Then follow **`sum_data`** into the second row. That link tells the agent to export the total. If the second step used `data0`, you would get all nine daily rows in Excel.

## 4. Your computer checks the plan

**Input** — The two proposed steps.

The next line to find in [nodes.py](../src/analyst/graph/nodes.py) is `plan = planning.validate(data, state)`.

[planning.py](../src/analyst/graph/planning.py) uses the existing [plan rules](../src/analyst/contracts/plan.py) and [tool rules](../src/analyst/tools/arguments.py). Here is what they check.

| If Gemini asks for… | What happens? |
|---|---|
| `export_excel` before the step that creates `sum_data` | The input does not exist yet. The agent can ask for a corrected plan. |
| `operation=average` | The tool accepts `mean`. The agent can ask for a correction. |
| A tool outside the registry | The run stops. |
| `operation=count` on the `count` column | The plan passes. The result would be 9. |

**Output** — The agent saves the accepted plan and sets the status to `ready`. The last example shows why [Phase 5](06-checks.md) adds an independent check.

## 5. LangGraph runs the two steps

**Input** — The accepted plan and the ID of the saved CSV.

LangGraph keeps a record of the current run. We call this record the **state**. Open [graph/state.py](../src/analyst/graph/state.py) next to [graph/nodes.py](../src/analyst/graph/nodes.py).

In `Workflow.prepare()`, find these lines.

~~~python
step = remaining(state)[0]
ids = tables(state)
~~~

`remaining()` finds the steps that still need work. `tables()` matches each usable table name to its saved file ID. Watch how the input changes after the first calculation.

| Function in `nodes.py` | Input | Output |
|---|---|---|
| `prepare()` | `data0` and the sum settings | A request to run `aggregate` on the CSV |
| `execute()` | The request | A table named `sum_data` with one row |
| `prepare()` | The new ID for `sum_data` | A request to export that table |
| `execute()` | The export request | An Excel workbook |

[service.py](../src/analyst/sandbox/service.py) prepares each job. [docker.py](../src/analyst/sandbox/docker.py) starts a fresh container with the Phase 4 image. We reused two Phase 3 functions inside Docker.

- [tables.py](../runner/recipes/tables.py) runs `aggregate()`. It adds `10 + 10 + 10 + 10 + 10 + 10 + 10 + 30 + 31`.
- [outputs.py](../runner/recipes/outputs.py) runs `workbook()`. It writes the column name and the value to Excel.

**Output** — Read `GET /api/v1/analyses/{run}/results`. Download the workbook through `GET /api/v1/artifacts/{artifact}/download` using the workbook output ID.

The status should be `completed`. The preview should show `sum_count = 131`.

## 6. Where did the result go?

Save the value of `$run.run_id` before you close the window. In a new window, use that ID and the same data folder.

| Location | What you can recover |
|---|---|
| `var/checkpoints.sqlite` | The question, saved plans, completed steps and any question that needs your answer. |
| `var/app.sqlite` | The record of each tool run and its result preview. |
| `var/artifacts/` | The input copy, tool instructions, result table and workbook. |

We added one field to the database in [003_attempt_summary.sql](../src/analyst/storage/migrations/003_attempt_summary.sql).

~~~sql
ALTER TABLE attempts ADD COLUMN summary_json TEXT;
~~~

[storage/attempts.py](../src/analyst/storage/attempts.py) saves the preview there. The function `describe()` in [reporting/results.py](../src/analyst/reporting/results.py) reads it when you use `status`.

**Input** — The run ID. **Output** — The saved result. You can make another copy without an API key or a new calculation.

Use the same results and download endpoints with your saved run ID.

## What if the plan needs to change?

**The agent needs your help.** Suppose the status is `waiting` and the question is “Which column should I add?” In [nodes.py](../src/analyst/graph/nodes.py), `wait_for_answer()` pauses here.

~~~python
answer = interrupt(state["question"])
~~~

Use `POST /api/v1/conversations/{cid}/messages` with `{"answer_to":"<run UUID>","text":"Use the count column"}` to resume that analysis.

**A tool fails.** In [test_graph.py](../tests/test_graph.py), the first plan cleans the file, then tries to add a column called `bad`. The second plan uses `count`. The test checks the exact order.

~~~python
assert jobs == ["inspect_file", "normalize", "aggregate", "aggregate"]
~~~

The agent kept the clean table. Only the failed calculation ran twice.

A run allows one clarification, one repair, four model calls and six successful analysis steps. The graph has three minutes per invocation. Resuming a saved question works. Recovery after a process crash is still open.

<details>
<summary>What if the nine built-in tools cannot do the calculation?</summary>

Ask “Use DuckDB SQL to find the median daily ticket count” with the CSV attached and `allow_code` set to `true`. If Gemini selects a script, the plan describes the task. A separate call in `prepare()` asks Gemini for the code. Docker runs it offline.

**Output** — An unchecked generated result has `candidate: true`. Export and reuse remain blocked.

</details>

## What did we test?

**Live run.** Gemini chose both tools in one call. We opened the workbook and checked cell A2. We also read the saved result without a key. That run used the original short header preview. We then added the complete sheet list in step 2.

**Automated tests.** All 62 tests passed. Ten used Docker. The suite used fixed replies for Gemini.

| Test file | What did we check? |
|---|---|
| [test_gemini.py](../tests/test_gemini.py) | The key goes in the request header. A rate limit returns a short error. |
| [test_graph.py](../tests/test_graph.py) | A paused run resumes once. A repair keeps completed work. Data rows stay out of the prompt. |
| [test_recipes.py](../tests/test_recipes.py) | A workbook with seven sheets keeps long column names. A formula in a header stays out of the sheet list. |
| [test_docker_graph.py](../tests/test_docker_graph.py) | The updated image runs the Excel, Python and SQL examples in real containers. |

Run `& .\scripts\verify-phase4.ps1` to repeat the suite. See [the test report](../var/phase4-tests.xml) or [the project plan](../plan.md).
