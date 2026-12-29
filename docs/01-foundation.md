# Phase 1 · Save the input

25 December 2026 · [Back to the guide](README.md)

## 1. Give the application a file

Create a conversation in the [API](12-api.md), upload [tickets.csv](../examples/tickets.csv) and submit a question with its attachment ID. The [request service](../src/analyst/services/requests.py) checks the selected file and creates a run with its own snapshot.

The [shared validator](../src/analyst/contracts/files.py) checks the extension, media type and file structure. The service rejects empty files and batches above the configured byte limit. The default is 16 MiB. The calculations run in Docker.

## 2. Save a separate copy

Suppose you change the ticket count for day nine after the first analysis. We need the original values to repeat that calculation.

The application saves a copy and gives it a unique ID. If you import the edited file, you get a new copy and a new ID.

| Location | What it contains |
|---|---|
| `var/artifacts/` | Saved files. Each filename is an artifact ID. |
| `var/app.sqlite` | A local SQLite database that records which files belong to each analysis. |

We chose SQLite because it runs on your computer without a separate database server. The [database code](../src/analyst/storage/db.py) applies numbered changes called migrations. The [first migration](../src/analyst/storage/migrations/001_initial.sql) creates the tables for runs and files.

Web uploads live in `var/uploads/` until selected. The [artifact store](../src/analyst/storage/artifacts.py) writes a separate snapshot for each run. If a database write fails, it removes the new files. A process crash can leave an unreferenced file.

## 3. Check the saved copy

The store uses two IDs to identify an input.

- **run_id** identifies the analysis.
- **artifact_id** identifies the saved file.

Use the [storage tests](../tests/test_storage.py) to see how `store.verify(run_id, artifact_id)` handles a replaced file.

The application checks that the file belongs to this run. It then compares the file size and SHA-256 checksum with the values saved at import.

A checksum helps detect a change even if the file size stays the same. For example, replacing 31 with 32 changes the checksum. This check tells us whether the saved bytes changed. It cannot tell us whether 31 was the correct ticket count.

## 4. Find the supporting code

| File | Why we use it |
|---|---|
| [config.py](../src/analyst/config.py) | Change the storage folder, size limit or log level without editing the code. |
| [logging_config.py](../src/analyst/logging_config.py) | Write event names and IDs without file contents. |
| [records.py](../src/analyst/contracts/records.py) | Check the format of run and file records. |
| [plan.py](../src/analyst/contracts/plan.py) | Catch duplicate step IDs and references to missing inputs. The future planner will use these checks. |

This project sits inside OneDrive. OneDrive can sync the files under `var/` even though Git ignores them. To keep analysis data outside OneDrive, set `ANALYST_DATA_DIR` before you import the file. Use that same folder for later commands.

[Next · Run the script](02-sandbox.md)
