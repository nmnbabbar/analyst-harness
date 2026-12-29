"""Run explicitly with pytest. Every selected case gets a fresh request."""

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from benchmark_providers import (
    check_reply,
    fixed_model,
    prepare_mail,
    receive,
    standalone,
)
from benchmark_report import record, score
from conftest import Workbench

from analyst.checks.policy import Rule
from analyst.storage.db import connect

CASES = json.loads(Path("evaluations/cases.json").read_text(encoding="utf8"))


@pytest.fixture(scope="module")
def batch():
    name = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:6]
    root = Path("var/evaluations", name).resolve()
    root.mkdir(parents=True)
    bench = Workbench(root)
    prepare_mail(bench.store)
    return root, bench, []


@pytest.fixture
def work(batch, monkeypatch):
    root, bench, _ = batch
    for key, value in {
        "ANALYST_DATA_DIR": str(root),
        "ANALYST_GMAIL_MAILBOX": "testbox@gmail.com",
        "ANALYST_API_TOKEN": uuid4().hex,
        "LANGSMITH_TRACING": "false",
        "GEMINI_API_KEY": "fake-key-for-tests",
        "ANALYST_GMAIL_SENDING": "false",
        "ANALYST_GMAIL_POLLING": "false",
        "ANALYST_GMAIL_AUTO_REPLY": "false",
    }.items():
        monkeypatch.setenv(key, value)
    return bench


def input_bytes(case):
    if "csv" in case:
        return case["csv"].encode()
    path = Path(case["file"]).resolve()
    assert path.is_relative_to(Path("examples").resolve()) and path.suffix == ".csv"
    data = path.read_bytes()
    if "replace" in case:
        old, new = case["replace"]
        assert data.count(old.encode()) == 1
        data = data.replace(old.encode(), new.encode())
    return data


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_case(case, batch, work, api, monkeypatch):
    root, _, rows = batch
    key = case["id"]
    calls = fixed_model(monkeypatch, key)
    row = {"id": key, "passed": False, "run": None, "status": "unavailable"}
    started = time.monotonic()
    try:
        data = input_bytes(case)
        if case["channel"] == "gmail":
            run, gmail, cfg = receive(work, case, data, monkeypatch)
            row["run"] = run
            result = standalone(work, run) if key == "G1" else work.process_mail(run)
            if key == "G2":
                check_reply(work, gmail, cfg, api, run)
        else:
            path = root / (key + ".csv")
            path.write_bytes(data)
            rule = Rule(**case["check"]) if "check" in case else None
            result = work.ask(
                case["prompt"], path, allow_code=case["allow_code"], check=rule
            )
            run = result["run_id"]
            row["run"] = run
            if "answer" in case:
                assert result["status"] == "waiting"
                if key == "C1":
                    assert all(
                        x in result["question"]
                        for x in ("count", "date", "invoice_id", "paid")
                    )
                result = work.resume(run, case["answer"])
        row["seconds"] = round(time.monotonic() - started, 3)
        row.update(
            status=result["status"],
            error=result.get("error"),
            checks=[c["verdict"] for c in result.get("checks", [])],
        )
        with connect(work.store.db) as db:
            row["tools"] = [
                r[0]
                for r in db.execute(
                    "SELECT tool FROM events WHERE run_id=? AND event='prepare.started' AND tool IS NOT NULL ORDER BY id",
                    (run,),
                )
            ]
        trace = api.get("/api/v1/analyses/" + run + "/trace")
        assert trace.status_code == 200
        score(key, result, calls, row, work, root, trace.json())
        row["passed"] = True
    except Exception as exc:
        row["failure"] = type(exc).__name__
        raise
    finally:
        row.setdefault("seconds", round(time.monotonic() - started, 3))
        row["calls"] = len(calls)
        row["repair_attempted"] = calls.count("code") > 1
        rows.append(row)
        record(root, rows)
