# Phase 5 · Why did we reject a script that ran successfully?

25 December 2026 · [Back to the guide](README.md)

Open [tickets.csv](../examples/tickets.csv). We have seven days with 10 tickets each. Then we receive 30 tickets on January 8 and 31 on January 9.

**Input** — “Flag each day when the ticket count exceeds three times the median of the previous seven days.”

**Expected output** — Only January 9. The word **exceeds** matters.

| Day | Count | Previous seven counts | Median | Limit | Flag |
|---|---:|---|---:|---:|---|
| January 1 to 7 | 10 each | Too little history | — | — | Blank |
| January 8 | 30 | 10, 10, 10, 10, 10, 10, 10 | 10 | 30 | FALSE |
| January 9 | 31 | 10, 10, 10, 10, 10, 10, 30 | 10 | 30 | TRUE |

The first script used `>=`. It flagged both dates. The script ran successfully and produced a readable file. We needed another way to check its answer.

## 1. Repeat the example without an API key

Start Docker Desktop in Linux mode. Open PowerShell in the project folder.

~~~powershell
docker build -t analyst-sandbox:phase5 ./runner
uv run --locked python examples/phase5.py
~~~

[examples/phase5.py](../examples/phase5.py) supplies fixed replies in place of Gemini. We do this so the first script always makes the same error. The graph, containers, file store, checks and report writer all run.

**Output** — The terminal prints the report path and `Checks ['reject', 'pass']`. Open `report.html` and `tickets.xlsx` in that folder. Each run gets a new folder under `var/phase5-demo/`.

## 2. Follow the run through the graph

In [Phase 4](05-agent.md), a generated script ended the analysis with a file that still needed review. We added a `check` node in [graph/build.py](../src/analyst/graph/build.py). Here is the path for this example.

~~~text
inspect           Container 1 reads the original CSV.
plan + prepare    The demo model supplies a plan and a script.
execute           Container 2 runs the script with >=.
check             Container 3 finds the extra alert. Reject.
plan + prepare    The demo model supplies a revised plan and script.
execute           Container 4 runs the script with >.
check             Container 5 verifies every row. Pass.
prepare + execute Container 6 writes the checked table to Excel.
END               The host writes the HTML report from saved evidence.
~~~

The graph still counts each model call before it runs. The example uses all four available calls. Only one repair is allowed.

### Who decides which answer is correct?

You select the rule. In [graph/commands.py](../src/analyst/graph/commands.py), `--check spikes` selects the seven-day rule. [checks/policy.py](../src/analyst/checks/policy.py) defines what the plan can do. [graph/planning.py](../src/analyst/graph/planning.py) checks the plan against that rule on both attempts.

For example, if you select `--check sum --column count`, a plan that counts rows fails before the calculation starts. This prevents a result of 9 when you want the sum of 131.

### What happens to the first answer?

[sandbox/service.py](../src/analyst/sandbox/service.py) saves the proposed table as a **candidate**. A candidate cannot feed another tool. [graph/state.py](../src/analyst/graph/state.py) keeps the rule and the candidate ID. It does not store the daily values.

Find this line in [nodes.py](../src/analyst/graph/nodes.py).

~~~python
return {"candidate_id": str(result.candidate_id), "status": "checking"}
~~~

The status sends the graph to `check()`. The step stays out of `completed` while the check runs.

### What goes into the next container?

[checks/verify.py](../src/analyst/checks/verify.py) checks the file IDs and checksums. It also checks that the attempt used this source and produced this candidate. It stages three files.

| File | Contents |
|---|---|
| `data0.csv` | Original daily counts |
| `candidate.parquet` | Proposed dates, counts, medians, thresholds and flags |
| `task.json` | The selected rule |

The script stays outside this container. The [runner](../runner/recipes/__init__.py) selects its own [validation.py](../runner/recipes/validation.py). Gemini cannot select this internal operation from the tool list.

The validator checks the table size, column names, dates and values. It sorts the original rows by date and requires one row per calendar day. A missing date makes seven rows an unreliable measure of seven days.

Find these two lines in `spikes()`.

~~~python
baseline = median([n for _, n in days[i - 7 : i]]) if i >= 7 else None
flag = None if threshold is None else count > threshold
~~~

The proposed script uses a pandas rolling window. The validator uses Python's `statistics.median` on the original seven counts. The slice ends before the current day.

**First output** — `flag_mismatch`. The graph sends the error code back for one repair. It keeps the rejected file out of the chart and workbook.

**Second output** — The check passes. The validator writes a new table from the checked values. The workbook reads the new file ID. Both original candidates stay in quarantine.

## 3. Read the evidence

[Migration 004](../src/analyst/storage/migrations/004_checks.sql) adds the `checks` table to `app.sqlite`. Each row links the rule version, run, attempt, source, candidate and decision. A pass also records a new file ID and the facts for the report.

[checks/evidence.py](../src/analyst/checks/evidence.py) validates the response. [checks/records.py](../src/analyst/checks/records.py) saves the verdict. [reporting/results.py](../src/analyst/reporting/results.py) matches each approved output to its evidence. [reporting/render.py](../src/analyst/reporting/render.py) writes an HTML file. It uses the checked facts and escapes text. Open **Evidence and file IDs** to trace each attempt. The chart shows up to 28 recent days. The workbook contains the full table.

If the second script fails, the report withholds the answer. Missing or repeated dates produce a warning and stop the run. Neither case produces a workbook.

## 4. Use your own Gemini request

[Set the key locally](05-agent.md). For a new run choose unused output filenames.

~~~powershell
$run = uv run analyst ask "Flag counts above three times the prior seven-day median and export to Excel" examples/tickets.csv --allow-code --check spikes --report spikes.html --save spikes.xlsx | ConvertFrom-Json
$run.checks | Format-Table verdict, reason, approved_id
~~~

For a single column, use a built-in operation. The next command checks the meaning of the operation against your explicit choice and recomputes the value.

~~~powershell
$total = uv run analyst ask "Sum the count column" examples/tickets.csv --check sum --column count --report total.html | ConvertFrom-Json
$total.checks[-1].facts
uv run analyst status $total.run_id --report another-copy.html
~~~

Expect **131** from nine populated rows. The last command reads the saved evidence. It needs no model call or new container.

| Check | Supported input | Reference calculation |
|---|---|---|
| `sum`, `mean`, `min`, `max`, `count` | One column of a CSV or XLSX. Use `--sheet` to select a worksheet. | Decimal arithmetic or a count of nonblank values. Exclude blanks. Whole results must match exactly. Fractional results allow a relative difference of 10⁻¹². |
| `spikes` | One CSV or single-sheet XLSX with `date` and `count`. Use `--allow-code`. | Compare all rows against seven previous consecutive days. Counts must be nonnegative whole numbers. |

These checks cover one original table. They do not verify arbitrary scripts, grouped calculations or joins. The user still selects the business rule. Without `--check`, the Phase 4 workflow applies. `--report` requires a checked run.

## 5. Repeat the tests

Run `& .\scripts\verify-phase5.ps1`. [test_checks.py](../tests/test_checks.py) covers rule changes, malformed tables, boundary values and HTML escaping. [test_docker_checks.py](../tests/test_docker_checks.py) tests the full graph with fixed replies and real Docker containers. It includes two failed attempts, a missing day, a wrong operation and a corrected workbook.

See [progress.md](../progress.md) for the latest results.
