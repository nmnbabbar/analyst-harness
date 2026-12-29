"""Opt in with ANALYST_TEST_DOCKER=1 after building the local runner image."""

import asyncio
import json
import os
import subprocess
from pathlib import Path

import pytest

from analyst.sandbox.docker import IMAGE
from analyst.services.analysis import execution

pytestmark = pytest.mark.skipif(
    os.getenv("ANALYST_TEST_DOCKER") != "1", reason="Requires the local Docker image"
)


@pytest.fixture
def job(work):
    item = work.store.ingest(Path("examples/tickets.csv"))
    service = execution(work.store)

    def execute(script, timeout=30):
        request = service.prepare(
            item.run_id, (item.artifact_id,), Path(script), timeout
        )
        return asyncio.run(service.run(request)).model_dump(mode="json")

    return execute


@pytest.mark.parametrize("extension", ["py", "sql"])
def test_total(job, extension, tmp_path):
    candidate = job(f"examples/total.{extension}")["candidate_id"]
    data = (tmp_path / "artifacts" / candidate).read_bytes()
    # Independently read the synthetic result in a fresh offline container.
    check = "import sys,io,pandas as pd; print(pd.read_parquet(io.BytesIO(sys.stdin.buffer.read())).to_json())"
    result = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "-i",
            "--network=none",
            "--memory=1g",
            "--entrypoint",
            "python",
            IMAGE,
            "-c",
            check,
        ],
        input=data,
        capture_output=True,
        timeout=30,
        check=True,
    )
    assert json.loads(result.stdout) == {"total": {"0": 131}}


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("import time; time.sleep(60)", "timeout"),
        ("raise ValueError('failure')", "execution_error"),
        ("open('result.parquet','wb').write(b'bad')", "invalid_output"),
    ],
)
def test_failure(job, code, expected, tmp_path):
    script = tmp_path / "example.py"
    script.write_text(code)
    assert job(script, 2 if expected == "timeout" else 20)["error_code"] == expected


def test_isolation(job, tmp_path):
    script = tmp_path / "isolation.py"
    script.write_text("""
import os
from pathlib import Path
import pandas as pd

assert os.getuid() == 10001
assert os.listdir('/sys/class/net') == ['lo']
assert os.statvfs('/input').f_flag & os.ST_RDONLY
assert os.statvfs('/').f_flag & os.ST_RDONLY
assert Path('/sys/fs/cgroup/memory.max').read_text().strip() == '1073741824'
pd.DataFrame({'ok':[True]}).to_parquet('result.parquet')
""")
    assert job(script)["candidate_id"]


def test_cleanup_stale_container(api, work):
    from test_api import submit

    from analyst.sandbox import containers
    from analyst.storage.db import connect
    from analyst.workers.analysis import claim

    _, run = submit(api)
    assert claim(work.store.db) == run
    token = containers.reserve(work.store.db, run)
    name = "analyst-" + token
    identifier = containers.docker(
        "create",
        "--pull=never",
        "--network=none",
        "--name",
        name,
        "--label",
        containers.LABEL + "=" + token,
        IMAGE,
    )
    try:
        containers.cleanup(work.store.db)
        assert (
            containers.docker("ps", "-aq", "--no-trunc", "--filter", "id=" + identifier)
            == identifier
        )
        with connect(work.store.db) as db:
            db.execute("UPDATE jobs SET lease_until=0 WHERE run_id=?", (run,))
        containers.cleanup(work.store.db)
        assert not containers.docker(
            "ps", "-aq", "--no-trunc", "--filter", "id=" + identifier
        )
    finally:
        if (
            containers.docker("ps", "-aq", "--no-trunc", "--filter", "id=" + identifier)
            == identifier
        ):
            containers.docker("rm", "--force", identifier)
