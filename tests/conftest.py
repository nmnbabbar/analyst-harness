"""Test the same request and worker boundaries used by the application."""

import asyncio
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from analyst.api.main import create_app
from analyst.config import Settings
from analyst.services import analysis, requests
from analyst.storage.artifacts import ArtifactStore
from analyst.workers.analysis import run_one


class Workbench:
    def __init__(self, root):
        self.store = ArtifactStore(root, 16 * 1024 * 1024)

    @property
    def settings(self):
        return Settings(_env_file=None)

    def process(self, run=None):
        return asyncio.run(run_one(self.store, self.settings, run))

    def process_mail(self, run=None):
        from analyst.gmail.auth import mailbox_key

        return asyncio.run(
            run_one(
                self.store,
                self.settings,
                run,
                mailbox=mailbox_key(self.settings.gmail_mailbox),
            )
        )

    def ask(
        self,
        question="How many tickets?",
        source="examples/tickets.csv",
        *,
        allow_code=False,
        check=None,
    ):
        cid = requests.create(self.store.db, "local")
        source = Path(source)
        item = requests.upload(
            self.store, cid, "local", source.name, "text/csv", source.read_bytes()
        )
        run = requests.submit(
            self.store,
            cid,
            "local",
            question,
            [UUID(item["id"])],
            allow_code=allow_code,
            rule=check,
        )
        return self.process(run)

    def resume(self, run, answer, *, gmail=False):
        cid = analysis.status(self.store, run)["conversation_id"]
        requests.resume(self.store.db, cid, run, answer)
        return self.process_mail(run) if gmail else self.process(run)

    def analyze(self, run, check=None):
        requests.enqueue_mail(self.store.db, self.settings.gmail_mailbox, run, check)
        return self.process_mail(run)

    def results(self, run):
        return asyncio.run(analysis.results(self.store, UUID(run)))

    def export(self, result, path):
        self.store.export(
            UUID(result["run_id"]), UUID(result["outputs"][-1]["artifact_id"]), path
        )

    def ingest(self, path, run=None):
        return self.store.ingest(Path(path), UUID(run) if run else None).model_dump(
            mode="json"
        )

    def tool(self, name, run, *inputs, save=None, **arguments):
        service = analysis.execution(self.store)
        request = service.prepare_tool(
            UUID(run), tuple(map(UUID, inputs)), name, arguments
        )
        result = asyncio.run(service.run(request))
        if save:
            self.store.export(UUID(run), result.artifact_id, save)
        return result.model_dump(mode="json", exclude_none=True)


@pytest.fixture
def work(tmp_path, monkeypatch):
    for name, value in {
        "ANALYST_DATA_DIR": str(tmp_path),
        "ANALYST_GMAIL_MAILBOX": "testbox@gmail.com",
        "ANALYST_API_TOKEN": "test-local-operator-credential",
        "LANGSMITH_TRACING": "false",
        "GEMINI_API_KEY": "fake-key-for-tests",
        "ANALYST_GMAIL_SENDING": "false",
        "ANALYST_GMAIL_POLLING": "false",
        "ANALYST_GMAIL_AUTO_REPLY": "false",
    }.items():
        monkeypatch.setenv(name, value)
    return Workbench(tmp_path)


@pytest.fixture
def api(work):
    settings = work.settings
    with TestClient(
        create_app(settings, start_workers=False),
        headers={"Authorization": "Bearer " + settings.api_token.get_secret_value()},
    ) as client:
        yield client
