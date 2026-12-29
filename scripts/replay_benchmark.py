"""Check saved benchmark links or serve their isolated workspace without workers."""

import argparse
import json
import re
from pathlib import Path
from uuid import UUID, uuid4

import uvicorn
from fastapi.testclient import TestClient

from analyst.api.main import create_app
from analyst.config import Settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", nargs="?", help="Batch directory name from the report")
    parser.add_argument(
        "--check", action="store_true", help="Verify the saved traces and exit"
    )
    args = parser.parse_args()
    batch = args.batch
    if not batch:
        report = Path("evaluations/results.md").read_text(encoding="utf8")
        batch = report.split("Batch `", 1)[1].split("`", 1)[0]
    if not re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{6}", batch):
        parser.error("Expected a benchmark batch ID")
    root = Path("var/evaluations", batch).resolve()
    if not (root / "app.sqlite").is_file():
        parser.error(
            "This batch has no local database. Run the benchmark on this machine first."
        )
    cfg = Settings(data_dir=root, log_level="WARNING", langsmith_tracing=False)
    if args.check:
        token = uuid4().hex
        cfg = Settings(
            _env_file=None,
            data_dir=root,
            api_token=token,
            log_level="WARNING",
            langsmith_tracing=False,
        )
        rows = json.loads((root / "results.json").read_text(encoding="utf8"))
        report = (root / "results.md").read_text(encoding="utf8")
        with TestClient(
            create_app(cfg, start_workers=False),
            headers={"Authorization": "Bearer " + token},
        ) as client:
            for row in rows:
                run = str(UUID(row["run"]))
                if "/trace/" + run not in report:
                    raise ValueError("Missing link for " + row["id"])
                path = "/api/v1/analyses/" + run
                response = client.get(path + "/trace")
                response.raise_for_status()
                for attempt in response.json()["attempts"]:
                    if attempt["file_type"] == "py":
                        client.get(
                            path + "/trace/scripts/" + attempt["attempt_id"]
                        ).raise_for_status()
        print(f"Verified {len(rows)} saved traces for {batch}")
    else:
        print(f"Serving benchmark {batch} without background workers")
        uvicorn.run(create_app(cfg, start_workers=False), host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
