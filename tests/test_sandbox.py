import asyncio
from pathlib import Path

import pytest

from analyst.sandbox.docker import SandboxError, read_frame
from analyst.sandbox.service import ExecutionService
from analyst.storage.artifacts import ArtifactStore, StorageError
from analyst.storage.db import connect


@pytest.mark.parametrize("payload", [b"short", b"PAR1xxxxFAIL", b"PAR1xxxxPAR1extra"])
def test_malformed_output(payload):
    async def check():
        stream = asyncio.StreamReader()
        stream.feed_data((12).to_bytes(8, "big") + payload)
        stream.feed_eof()
        with pytest.raises(SandboxError):
            await read_frame(stream, 12)

    asyncio.run(check())


def test_quarantine_and_staging(tmp_path):
    class Fake:
        async def execute(self, directory, seconds, limit):
            self.folder = directory
            assert sorted(p.name for p in directory.iterdir()) == [
                "data0.csv",
                "task.sql",
            ]
            return b"PAR1xxxxPAR1"

    store = ArtifactStore(tmp_path, 4096)
    item = store.ingest(Path("examples/tickets.csv"))
    provider = Fake()
    service = ExecutionService(store, provider)
    script = Path("examples/total.sql")
    request = service.prepare(item.run_id, (item.artifact_id,), script)
    outcome = asyncio.run(service.run(request))
    assert not provider.folder.exists()
    assert store.verify(item.run_id, outcome.candidate_id).kind == "candidate"
    with pytest.raises(StorageError):
        service.prepare(item.run_id, (outcome.candidate_id,), script)


def test_timeout_recorded(tmp_path):
    class Slow:
        async def execute(self, directory, seconds, limit):
            self.folder = directory
            raise TimeoutError

    store = ArtifactStore(tmp_path, 4096)
    item = store.ingest(Path("examples/tickets.csv"))
    provider = Slow()
    service = ExecutionService(store, provider)
    request = service.prepare(
        item.run_id, (item.artifact_id,), Path("examples/total.py")
    )
    assert asyncio.run(service.run(request)).error_code == "timeout"
    assert not provider.folder.exists()
    with connect(store.db) as db:
        assert tuple(
            db.execute("SELECT status,error_code,candidate_id FROM attempts").fetchone()
        ) == ("failed", "timeout", None)
