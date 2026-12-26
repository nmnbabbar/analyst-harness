# Phase 3 · What happens when you ask for a total?

Imagine you receive [tickets.csv](../examples/tickets.csv) and want to know **how many tickets came in over nine days**.

In Phase 2, we wrote [total.py](../examples/total.py) to answer that question. If we wanted the average instead, we had to change the script.

In Phase 3, we wrote a reusable function called `aggregate()`. You give it a column and a calculation. Change `sum` to `mean` and the same function calculates the daily average.

## Where does the AI fit?

With `analyst tool`, you choose the settings in PowerShell. With [Phase 4](05-agent.md), you can use `analyst ask` and let Gemini choose them.

~~~text
Manual      You choose aggregate, count, sum
                       |
                       v
            Check the request on your computer
                       |
                       v
            Read the CSV and add the numbers in Docker
                       |
                       v
            Save the table and show 131 in PowerShell
~~~

A **tool** is an operation the application offers. A **recipe** is the Python code that performs a built-in operation inside Docker. This explains the two folders you see in the editor.

| Folder | Main question | Where it runs |
|---|---|---|
| [src/analyst/tools](../src/analyst/tools/) | What did the caller request, and do we accept it? | On your computer |
| [runner/recipes](../runner/recipes/) | How do we read the data, calculate the answer and make the file? | Inside the container |

## Follow one request through the files

### 1. You choose what to calculate

After [building the current image](../README.md#run-the-sandbox), run these commands from the project folder.

~~~powershell
$file = uv run analyst ingest examples/tickets.csv | ConvertFrom-Json
$total = uv run analyst tool aggregate $file.run_id $file.artifact_id --arg column=count --arg operation=sum | ConvertFrom-Json
$total.summary.preview
~~~

The first command saves a copy of the CSV. The second asks for a calculation on that copy. The last line shows the answer.

| Part of the command | Meaning |
|---|---|
| `aggregate` | Calculate one summary value, or one value per group. |
| `$file.run_id` | Which analysis are we working on? |
| `$file.artifact_id` | Which saved file should we read? |
| `column=count` | Read the column named **count**. Each cell holds one day's ticket total. |
| `operation=sum` | Add the values in that column. |

**Why use sum when the column is called count?** The file has nine rows. The operation `count` would return **9** because it counts filled cells. The operation `sum` returns **131** because it adds their values. Both commands can run successfully. The future agent must choose the one that answers your question.

### 2. The application checks your request

[cli.py](../src/analyst/cli.py) receives the command and calls [commands.py](../src/analyst/tools/commands.py). Its `parameters()` function turns the two settings into a Python dictionary.

~~~python
{"column": "count", "operation": "sum"}
~~~

[registry.py](../src/analyst/tools/registry.py) holds the list of available tools. Find this line in `TOOLS`.

~~~python
define("aggregate", "Summarize one column, optionally by group.", args.Aggregate)
~~~

Each entry is a LangChain `BaseTool`. Its `_run()` method builds the sandbox instructions. Only the execution service can access files and start Docker.

That line connects the name `aggregate` to its rules in [arguments.py](../src/analyst/tools/arguments.py). Open the `Aggregate` class there. It requires a column and an operation. It also accepts an optional list of grouping columns.

For example, `operation=average` fails here because the accepted name is `mean`. The application can catch this before it starts Docker. A misspelled column such as `coutn` will only fail when the recipe reads the actual file.

The [tools package file](../src/analyst/tools/__init__.py) contains a short description. The other folder's `__init__.py` does more work, as you will see in step 4.

### 3. The application sends two files to Docker

We extended [service.py](../src/analyst/sandbox/service.py) from Phase 2. Its `prepare_tool()` function checks that the file belongs to the run and saves the instructions. The [staging module](../src/analyst/sandbox/staging.py) reads the verified bytes and puts two copies in a temporary folder.

~~~text
/input/data0.csv     The nine daily counts
/input/task.json     The calculation we selected
~~~

Here is the content of `task.json` for this example.

~~~json
{
  "name": "aggregate",
  "args": {
    "sheet": null,
    "column": "count",
    "operation": "sum",
    "group_by": []
  }
}
~~~

A CSV has no worksheet to select. The empty group list means we want one total for the entire file.

[docker.py](../src/analyst/sandbox/docker.py) starts the container. The [Dockerfile](../runner/Dockerfile) copies our recipes into the image when we build it. This is why the Phase 3 commands require a new image. The [build rules](../runner/.dockerignore) select the runner files to include.

### 4. The container reads the CSV and adds the numbers

[entrypoint.py](../runner/entrypoint.py) finds `task.json` and calls `write_recipe()`.

[recipes/__init__.py](../runner/recipes/__init__.py) opens the instructions. Look at its `OPERATIONS` dictionary. The entry `"aggregate": tables.aggregate` points to the function that does the calculation.

[inputs.py](../runner/recipes/inputs.py) reads the CSV into a pandas table. It keeps the original text so an invoice ID such as `001` keeps its zeros. It also rejects duplicate column names because two columns called `count` would make the request ambiguous.

**[tables.py](../runner/recipes/tables.py) is where the addition happens.** Open `aggregate()`. It converts the selected column to numbers and adds them.

~~~text
10 + 10 + 10 + 10 + 10 + 10 + 10 + 30 + 31 = 131
~~~

The function returns a table with one column, `sum_count`, and one row, `131`. If you want to understand the calculation first, start in this file.

### 5. The answer comes back to your computer

[outputs.py](../runner/recipes/outputs.py) turns the table into a Parquet file. Parquet is a format for storing tables. The recipe opens the file again and checks that the saved table matches the one in memory. The runner sends a small preview and the file back together.

[results.py](../src/analyst/tools/results.py) receives those bytes on your computer. Its `unpack()` function separates the preview from the file and checks the size and file markers. This is why both files exist. One writes the file inside Docker. The other checks what came back.

[artifacts.py](../src/analyst/storage/artifacts.py) saves the file and gives it a new ID. PowerShell gets both the ID and the preview.

| Value | What it points to |
|---|---|
| `$file.artifact_id` | The original nine daily counts |
| `$total.artifact_id` | The new one-row table with the total |
| `$total.summary.preview` | A small view of the result, here `sum_count = 131` |

The database uses `verified` for built-in outputs that pass the file checks. These checks would still pass if we accidentally asked for the row count of 9. Checking the meaning of the answer is planned for Phase 5. Results from custom Python and SQL scripts stay in quarantine.

## How does one tool use the result of another?

Imagine you want the total in Excel and a chart of daily activity. Which file should you give to each tool?

~~~powershell
uv run analyst tool export_excel $file.run_id $total.artifact_id --save total.xlsx
uv run analyst tool chart $file.run_id $file.artifact_id --arg kind=line --arg x=date --arg y=count --save tickets.png
~~~

Excel gets the **result** because you want one total. The chart gets the **original CSV** because it needs all nine dates and counts. The total alone has lost that detail. Choosing the correct input for each step is part of the future agent's job.

Both tools use [outputs.py](../runner/recipes/outputs.py). Its `workbook()` function makes the Excel file. Its `chart()` function draws the graph. Use a new filename each time to avoid overwriting an existing file.

## Why does reconcile.py have its own file?

[reconcile.py](../runner/recipes/reconcile.py) answers a different question. **Which invoices still need payment?** It needs two files and a rule for partial payments.

In [invoices.csv](../examples/invoices.csv), invoice A is for 100. In [payments.csv](../examples/payments.csv), A appears twice, once for 60 and once for 40. The function adds the payments first. It then subtracts 100 from the amount due. A is settled.

The other invoices have balances of 30 and 80. The outstanding total is **110**. Payment D has no matching invoice, so the report flags it separately.

<details>
<summary>Run the invoice example</summary>

Use the same run ID for both files. Put the invoices first. Each invoice needs a unique ID. Use one currency with up to two decimal places.

~~~powershell
$bills = uv run analyst ingest examples/invoices.csv | ConvertFrom-Json
$payments = uv run analyst ingest examples/payments.csv --run-id $bills.run_id | ConvertFrom-Json
$report = uv run analyst tool reconcile $bills.run_id $bills.artifact_id $payments.artifact_id --arg key=invoice_id --arg billed=billed --arg paid=paid | ConvertFrom-Json
$report.summary.preview | Format-Table
~~~

</details>

## Where do the other tools fit?

| If you want to… | Choose | Read |
|---|---|---|
| See the worksheets and headers | `inspect_file` | [inputs.py](../runner/recipes/inputs.py) |
| Find missing values and likely data types | `profile_dataset` | [tables.py](../runner/recipes/tables.py) |
| Trim spaces and remove empty rows | `normalize` | [tables.py](../runner/recipes/tables.py) |
| Find repeated IDs | `detect_duplicates` | [tables.py](../runner/recipes/tables.py) |
| Compare the totals for two periods | `compare_periods` | [tables.py](../runner/recipes/tables.py) |
| Run your own Python or SQL | `run_python` or `query_files` | [Phase 2 script runner](02-sandbox.md) |

<details>
<summary>Settings and file limits</summary>

- Run `uv run analyst tools` to see the settings. Repeat `--arg` for each grouping column or duplicate key.
- For a workbook with several sheets, inspect it first. Then select one with `--arg sheet=Daily`. For reconciliation, normalize each selected sheet first and pass both result IDs.
- Use unique headers in the first row. The built-in reader accepts up to 100,000 data rows and 256 columns. Resolve Excel errors and supply calculated values for formula cells.
- Normalization removes exact duplicates only with `--arg drop_duplicates=true`. Duplicate detection skips rows where a key is missing.
- A zero starting value leaves percentage change blank. Charts use 1 to 500 complete rows in input order.
- Previews show up to five rows and twelve columns. They shorten long text to 100 characters. The complete result stays in storage.

</details>

<a id="6-what-did-we-test"></a>

## What did we test?

**All 41 tests passed on 25 December 2026.** Seven used Docker Desktop. The verification script found no new analysis containers after the run.

- [test_registry.py](../tests/test_registry.py) checks tool names, settings, input ownership and script routing.
- [test_recipes.py](../tests/test_recipes.py) runs the calculations on sample files. It passes the result through memory in place of Docker. This is how we checked the total of 131, partial payments and the Excel and chart outputs.
- [test_docker_tools.py](../tests/test_docker_tools.py) checks the complete path from the CSV through Docker to an Excel file. It ran both tools in Docker. It checked the total of 131 and confirmed that the Excel tool produced a file.

To build the image and run the full suite, open PowerShell in the project folder with Docker Desktop running.

~~~powershell
& .\scripts\verify-phase5.ps1
~~~

The [current script](../scripts/verify-phase5.ps1) includes the seven original Docker cases. It saves the latest results in `var/phase5-tests.xml`. The original report remains in `var/phase3-tests.xml`.

[Run the tests](../README.md#run-the-sandbox) · [Back to the project guide](README.md)
