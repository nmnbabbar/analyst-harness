# What we tested in Phases 1 and 2

25 December 2026 · [Back to the guide](README.md)

**All 26 tests passed** in the last full run on Windows with Docker Desktop. The run took 27.73 seconds. Twenty tests ran without Docker. Six used real containers.

## 1. Did both scripts calculate the correct total?

Yes. The Python script and the SQL script each returned **131 tickets**.

For each script, the test opened the result in a second container and compared the value with the total we calculated by hand. This checked the saved file as well as the calculation.

The test knew the correct answer in advance. A new user question will need its own checks.

## 2. What happened when something went wrong?

These four cases and the two calculations above make up the [six live Docker tests](../tests/test_docker.py).

| What we tried | What happened |
|---|---|
| Run a script that sleeps for 60 seconds with a two-second limit | The harness stopped the attempt and returned `timeout`. |
| Run a script that raises a Python error | The harness returned `execution_error`. |
| Write three bytes instead of a complete result | The harness returned `invalid_output`. |
| Inspect the container from inside | The test confirmed a non-root user, read-only input and system files, a 1 GiB memory limit and only the local loopback network interface. |

We also checked Docker after the Phase 2 test run. No AnalystHarness containers remained.

## 3. Which tests used a mock?

Two tests used a **fake runner**. It stands in for Docker and gives the application a specific response.

- One returned sample bytes. We checked that the service removed the temporary folder and blocked the candidate from further use.
- One raised a timeout immediately. We checked that SQLite recorded the failure without a result file.

This lets us test the application's response without waiting for a container to start. The live timeout test checks whether Docker execution actually stops.

## 4. What did the other tests cover?

| Test file | Cases | What we checked |
|---|---:|---|
| [test_cli.py](../tests/test_cli.py) | 2 | Commands return readable JSON, logs omit the sample filename and a zero size limit fails. |
| [test_plan.py](../tests/test_plan.py) | 2 | Reject missing inputs, duplicate step IDs and attempts to reuse an output name. |
| [test_storage.py](../tests/test_storage.py) | 11 | Reopen saved data, reject a wrong run ID, detect changed files, enforce size limits and undo failed database changes. |
| [test_sandbox.py](../tests/test_sandbox.py) | 5 | The two fake runners above plus three simulated data streams. The reader rejected incomplete bytes, a bad closing marker and extra bytes. |

## 5. Run the tests yourself

Open PowerShell in the project folder. After [setup](../README.md#run-locally), run the local checks.

~~~powershell
$env:ANALYST_TEST_DOCKER = "0"
uv run --locked pytest -q -rs
~~~

The Phase 2 suite had 20 passes and six skipped Docker cases. See [Phase 3](04-tools.md) for current coverage.

To run the current suite with Docker, start Docker Desktop in Linux container mode. Build the image on the first run and whenever the runner changes.

~~~powershell
docker build -t analyst-sandbox:phase5 ./runner
$env:ANALYST_TEST_DOCKER = "1"
uv run --locked --with-requirements runner/requirements.txt python -m pytest -v
~~~

To repeat only the Docker cases, keep the variable set to 1 and run this command.

~~~powershell
uv run --locked pytest -v tests/test_docker.py tests/test_docker_tools.py
~~~

## 6. What do we still need to test?

- **Excel files.** Phase 2 used CSV. Phase 3 added workbook checks.
- **Recovery after a crash.** Closing the host process during a job can leave a file, container or unfinished database record behind.
- **Analysis accuracy.** Future tests must check whether the agent understands a question, selects the right calculation and reports the correct result.
