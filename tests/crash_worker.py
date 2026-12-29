"""Child process for crash tests. Always use a synthetic model and a test database."""

import asyncio
import json
import os
import sys
from pathlib import Path

from analyst.config import Settings
from analyst.models.gemini import Gemini
from analyst.sandbox.docker import DockerSandbox
from analyst.services import analysis
from analyst.storage.artifacts import ArtifactStore
from analyst.workers.analysis import run_one


async def generate(self, instruction, context, schema):
    if boundary == "plan":
        os._exit(86)
    return {
        "objective": "Ticket total",
        "steps": [
            {
                "id": "total",
                "tool": "aggregate",
                "inputs": ["data0"],
                "args": {"operation": "sum", "column": "count"},
                "output": "total",
            }
        ],
    }


async def sandbox(self, directory, seconds, limit):
    spec = json.loads((directory / "task.json").read_bytes())
    summary = {"columns": ["sum_count"], "rows": 1, "preview": [{"sum_count": 131}]}
    if spec["name"] == "inspect_file":
        summary["sheets"] = [dict(sheet="data", rows=1, columns=["count"])]
    elif boundary == "attempt":
        os._exit(86)
    return json.dumps(summary).encode() + b"\nPAR1xxxxPAR1"


def stop_before_checkpoint(db, run, name, **details):
    if name == boundary + ".completed":
        os._exit(86)
    original_event(db, run, name, **details)


if __name__ == "__main__":
    root, boundary, run = sys.argv[1:]
    settings = Settings(
        _env_file=None,
        data_dir=Path(root),
        GEMINI_API_KEY="test",
        LANGSMITH_TRACING=False,
        gmail_polling=False,
        gmail_sending=False,
    )
    store = ArtifactStore(settings.data_dir, settings.max_artifact_bytes)
    original_event = analysis.event
    analysis.event = stop_before_checkpoint
    Gemini.generate = generate
    if boundary != "check":
        DockerSandbox.execute = sandbox
    print(asyncio.run(run_one(store, settings, run)))
