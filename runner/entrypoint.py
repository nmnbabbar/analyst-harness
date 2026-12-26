"""Runs only in the disposable Linux image."""

import os
import shutil
import subprocess
import sys
from pathlib import Path


def query():
    import duckdb
    import pandas as pd

    db = duckdb.connect(config={"threads": 1, "memory_limit": "384MB"})
    readers = {".csv": pd.read_csv, ".xlsx": pd.read_excel, ".parquet": pd.read_parquet}
    for path in sorted(Path("/input").glob("data*")):
        db.register(path.stem, readers[path.suffix](path))
    sql = Path("/input/task.sql").read_text(encoding="utf-8-sig")
    db.execute("SET enable_external_access=false")
    db.execute("SET lock_configuration=true")
    statements = db.extract_statements(sql)
    if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
        raise ValueError("Expected one SELECT")
    db.execute(sql).fetch_arrow_table().to_pandas().to_parquet(
        "result.parquet", index=False
    )


def write_recipe(directory, stream):
    from runner.recipes import run

    payload = run(directory)
    stream.write(len(payload).to_bytes(8, "big"))
    stream.write(payload)


if __name__ == "__main__":
    if Path("/input/task.json").exists():
        # Isolated Python ignores the script directory. Load only the image's recipes.
        sys.path.insert(0, "/runtime")
        write_recipe(Path("/input"), sys.stdout.buffer)
        sys.exit(0)
    if Path("/input/task.sql").exists():
        query()
    else:
        subprocess.run(
            [sys.executable, "-IB", "/input/task.py"], check=True, stdout=sys.stderr
        )
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open("result.parquet", flags), "rb") as result:
        size = os.fstat(result.fileno()).st_size
        sys.stdout.buffer.write(size.to_bytes(8, "big"))
        shutil.copyfileobj(result, sys.stdout.buffer)
