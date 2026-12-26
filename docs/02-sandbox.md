# Phase 2 · Run a script

25 December 2026 · [Back to the guide](README.md)

## 1. Choose a script

We wrote two scripts to answer the same question. How many tickets did we receive?

- [total.py](../examples/total.py) uses pandas to add the values in the count column.
- [total.sql](../examples/total.sql) uses DuckDB to add the same values with SQL.

After you [build the Docker image](../README.md#run-the-sandbox), use the IDs from [Phase 1](01-foundation.md) in the same PowerShell window.

~~~powershell
uv run analyst execute $inputRecord.run_id $inputRecord.artifact_id examples/total.py
uv run analyst execute $inputRecord.run_id $inputRecord.artifact_id examples/total.sql
~~~

Each command creates an **attempt**. An attempt is one execution of one script. The two attempts share the same input file.

## 2. Prepare a temporary workspace

[service.py](../src/analyst/sandbox/service.py) checks the input file and saves a copy of the script. This lets us see which code produced a result even if we edit the script later.

The service copies the two files into a temporary folder. For the Python example, the container sees these names.

~~~text
/input/data0.csv
/input/task.py
~~~

## 3. Start the container

The [Dockerfile](../runner/Dockerfile) defines a reusable image with Python and the [analysis libraries](../runner/requirements.txt). A container is a running instance of that image.

[docker.py](../src/analyst/sandbox/docker.py) creates a fresh container for each attempt. A script starts with a clean workspace each time.

| Control | Why we use it |
|---|---|
| Read-only input folder | The script cannot overwrite the input. |
| Network disabled | The script can work offline without contacting external services. |
| Non-root user and read-only system files | Limit what the script can change. |
| One CPU, 1 GiB of memory and 64 processes | Limit how much of the computer one job can use. |
| 128 MiB of temporary space | Give the script room to write its result. |
| 30-second execution limit | Stop a script that takes too long. Docker setup and cleanup take additional time. |

## 4. Calculate the total

[entrypoint.py](../runner/entrypoint.py) runs inside the container.

For Python, it starts the supplied script. For SQL, it loads the file as a table called `data0` and runs one SELECT statement. For an Excel workbook, the SQL loader reads the first worksheet.

Both paths write a table to `/work/result.parquet`. Parquet is a file format that keeps column names and data types.

| total |
|---:|
| 131 |

## 5. Save the result and remove the container

The runner sends the file size and the file contents to the host. The host checks the size and the markers at both ends of the file. It then removes the container and saves the output as a **candidate**. A candidate is a result that still needs review.

The command prints three fields.

| Field | Meaning |
|---|---|
| `attempt_id` | Which execution produced the result |
| `duration_ms` | How long the attempt took in milliseconds |
| `candidate_id` | The filename to look for in `var/artifacts/` |

The [attempts table](../src/analyst/storage/migrations/002_attempts.sql) links the result to the input and script. A failed attempt records an error code. The run can still show pending because the CLI updates each attempt separately.

## Why does the result need review?

Suppose you ask for days with **more than 30 tickets**. A script that uses `>= 30` will include days eight and nine. The correct answer is day nine only.

Both scripts could produce a valid file. The file checks cannot catch that mistake. The service blocks further use of a candidate until we add an independent check and a way to approve it.

[Next · See what we tested](03-tests.md)
