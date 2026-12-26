"""Opt in with ANALYST_TEST_DOCKER=1 after building the local runner image."""

import json
import os
import subprocess

import pytest

from analyst.cli import main
from analyst.sandbox.docker import IMAGE

pytestmark = pytest.mark.skipif(
    os.getenv("ANALYST_TEST_DOCKER") != "1", reason="Requires the local Docker image"
)


@pytest.fixture
def job(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ANALYST_DATA_DIR", str(tmp_path))
    assert main(["ingest", "examples/tickets.csv"]) == 0
    record = json.loads(capsys.readouterr().out)
    return ["execute", record["run_id"], record["artifact_id"]]


@pytest.mark.parametrize("extension", ["py", "sql"])
def test_total(job, extension, capsys, tmp_path):
    assert main([*job, f"examples/total.{extension}"]) == 0
    candidate = json.loads(capsys.readouterr().out)["candidate_id"]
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
def test_failure(job, code, expected, tmp_path, capsys):
    script = tmp_path / "example.py"
    script.write_text(code)
    timeout = "2" if expected == "timeout" else "20"
    assert main([*job, str(script), "--timeout", timeout]) == 1
    assert json.loads(capsys.readouterr().out)["error_code"] == expected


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
    assert main([*job, str(script)]) == 0
