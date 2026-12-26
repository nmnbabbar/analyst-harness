"""Offline demonstration. A fixed model supplies one wrong script and one correction."""

import asyncio
from pathlib import Path
from uuid import uuid4

from analyst.checks.policy import Rule
from analyst.graph.session import invoke, start
from analyst.reporting.render import render
from analyst.sandbox.docker import DockerSandbox
from analyst.sandbox.service import ExecutionService
from analyst.storage.artifacts import ArtifactStore

QUESTION = "Flag daily tickets above three times the preceding seven-day median. Export the checked table."
# This is sent as text to the sandbox. The host never imports or executes it.
SOURCE = """
import pandas as pd
table = pd.read_csv('/input/data0.csv').sort_values('date')
table['baseline'] = table['count'].shift(1).rolling(7).median()
table['threshold'] = 3 * table['baseline']
table['flag'] = (table['count'] > table['threshold']).astype('boolean')
table.loc[table['baseline'].isna(), 'flag'] = pd.NA
table.to_parquet('/work/result.parquet', index=False)
"""


class DemoModel:
    async def generate(self, instruction, context, schema):
        if "tools" in context:
            return {
                "objective": QUESTION,
                "steps": [
                    {
                        "id": "detect",
                        "tool": "run_python",
                        "inputs": ["data0"],
                        "args": {"task": "Find ticket spikes"},
                        "output": "daily",
                    },
                    {
                        "id": "export",
                        "tool": "export_excel",
                        "inputs": ["daily"],
                        "args": {},
                        "output": "book",
                    },
                ],
            }
        # Make the first attempt include Jan 8, then correct it on feedback.
        return {
            "source": SOURCE
            if context.get("previous_error") == "flag_mismatch"
            else SOURCE.replace(" > ", " >= ")
        }


async def main():
    root = Path("var/phase5-demo") / str(uuid4())
    store = ArtifactStore(root.resolve(), 16 * 1024 * 1024)
    initial = start(
        store,
        QUESTION,
        [Path("examples/tickets.csv")],
        True,
        Rule(kind="spikes").model_dump(),
    )
    result = await invoke(
        ExecutionService(store, DockerSandbox()), DemoModel(), initial=initial
    )
    report = root / "report.html"
    report.write_text(render(result), encoding="utf-8")
    print(report.resolve())
    print(
        "Run",
        result["run_id"],
        "Checks",
        [entry["verdict"] for entry in result["checks"]],
    )
    if result["status"] != "completed":
        raise SystemExit(result["error"])
    output = result["outputs"][-1]
    assert output["type"] == "xlsx" and not output["candidate"]
    (root / "tickets.xlsx").write_bytes(
        (store.files / output["artifact_id"]).read_bytes()
    )


if __name__ == "__main__":
    asyncio.run(main())
