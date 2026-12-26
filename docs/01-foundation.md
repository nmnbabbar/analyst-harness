# Phase 1 · Save the input

25 December 2026 · [Back to the guide](README.md)

## 1. Give the application a file

Run this command from the project folder.

~~~powershell
$inputRecord = uv run analyst ingest examples/tickets.csv | ConvertFrom-Json
~~~

The [command-line interface](../src/analyst/cli.py) sends the file to the [artifact store](../src/analyst/storage/artifacts.py). An **artifact** is a file the application keeps for an analysis.

The store checks that the file has a CSV or XLSX extension. It rejects empty files and files larger than the configured limit. The default limit is 16 MiB.

At this stage, the application copies the bytes. It reads the rows and columns later, inside Docker.

## 2. Save a separate copy

Suppose you change the ticket count for day nine after the first analysis. We need the original values to repeat that calculation.

The application saves a copy and gives it a unique ID. If you import the edited file, you get a new copy and a new ID.

| Location | What it contains |
|---|---|
| `var/artifacts/` | Saved files. Each filename is an artifact ID. |
| `var/app.sqlite` | A local SQLite database that records which files belong to each analysis. |

We chose SQLite because it runs on your computer without a separate database server. The [database code](../src/analyst/storage/db.py) applies numbered changes called migrations. The [first migration](../src/analyst/storage/migrations/001_initial.sql) creates the tables for runs and files.

The store uses a hard link to give the temporary copy its final name without copying the bytes again. This requires a filesystem that supports hard links, such as NTFS. If the database rejects the new record, the store removes the copy.

## 3. Check the saved copy

The first command stored two IDs in `$inputRecord`.

- **run_id** identifies the analysis.
- **artifact_id** identifies the saved file.

Use both IDs to check the copy.

~~~powershell
uv run analyst verify $inputRecord.run_id $inputRecord.artifact_id
~~~

The application checks that the file belongs to this run. It then compares the file size and SHA-256 checksum with the values saved at import.

A checksum helps detect a change even if the file size stays the same. For example, replacing 31 with 32 changes the checksum. This check tells us whether the saved bytes changed. It cannot tell us whether 31 was the correct ticket count.

## 4. Find the supporting code

| File | Why we use it |
|---|---|
| [config.py](../src/analyst/config.py) | Change the storage folder, size limit or log level without editing the code. |
| [logging_config.py](../src/analyst/logging_config.py) | Send logs to a separate stream so PowerShell can read the JSON result. |
| [records.py](../src/analyst/contracts/records.py) | Check the format of run and file records. |
| [plan.py](../src/analyst/contracts/plan.py) | Catch duplicate step IDs and references to missing inputs. The future planner will use these checks. |

This project sits inside OneDrive. OneDrive can sync the files under `var/` even though Git ignores them. To keep analysis data outside OneDrive, set `ANALYST_DATA_DIR` before you import the file. Use that same folder for later commands.

[Next · Run the script](02-sandbox.md)
