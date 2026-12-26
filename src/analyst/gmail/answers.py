"""Build answers from saved outputs. Never use model prose or input files as attachments."""

import asyncio
import csv
import io
import math
import re
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from analyst.gmail.auth import MailError
from analyst.graph.session import invoke
from analyst.sandbox.docker import DockerSandbox
from analyst.sandbox.service import ExecutionService
from analyst.storage.artifacts import ArtifactStore


@dataclass(frozen=True)
class Answer:
    text: str
    attachments: tuple[tuple[str, bytes], ...]


def _daily(store: ArtifactStore, run: UUID, source_id: str, rows: int) -> bool:
    # A row count alone does not establish how many days the input covers.
    source, data = store.read(run, UUID(source_id))
    if source.kind != "input" or source.file_type != "csv" or not rows:
        return False
    try:
        records = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
        dates = {date.fromisoformat(row["date"]) for row in records}
    except (csv.Error, KeyError, TypeError, ValueError):
        return False
    return len(dates) == rows and (max(dates) - min(dates)).days + 1 == rows


def _checked(store: ArtifactStore, run: UUID, result: dict, question: str) -> str:
    checks = result.get("checks") or []
    if not checks or checks[-1]["verdict"] != "pass":
        raise MailError("gmail.check_required")
    check = checks[-1]
    first = result["outputs"][0]
    if (
        check["approved_id"] != first["artifact_id"]
        or check["check_id"] != first.get("check_id")
        or check["rule"] != result["rule"]
    ):
        raise MailError("gmail.check_mismatch")
    rule = check["rule"]
    facts = check["facts"]
    if rule["kind"] == "spikes":
        return f"{facts['alerts']} alerts across {facts['eligible']} eligible days."
    value = facts["value"]
    rows = facts["rows"]
    included = facts["included"]
    if (
        rule["kind"] == "sum"
        and rule["column"] == "count"
        and included == rows
        and re.search(r"\btickets\b", question, re.I)
        and re.search(r"\bdays\b", question, re.I)
        and _daily(store, run, check["source_id"], rows)
    ):
        return f"We received {value} tickets across {rows} days."
    return f"{rule['kind'].capitalize()} of {rule['column']}: {value}.\nThe calculation included {included} of {rows} rows."


def _summary(outputs: list[dict]) -> str:
    for item in reversed(outputs):
        if item["tool"] != "aggregate" or item.get("rows") != 1:
            continue
        preview = item.get("preview", [])
        if len(preview) == 1 and len(preview[0]) == 1:
            label, value = next(iter(preview[0].items()))
            if (
                re.fullmatch(r"[\w .-]{1,100}", label)
                and type(value) in (int, float)
                and math.isfinite(value)
            ):
                return f"{label.replace('_', ' ').capitalize()}: {value}.\nThis calculation was not independently checked."
    return ""


def compose(store: ArtifactStore, run: UUID, result: dict, question: str) -> Answer:
    if (
        result["run_id"] != str(run)
        or result["status"] != "completed"
        or not result["outputs"]
    ):
        raise MailError("gmail.result_unavailable")
    files = []
    total = 0
    for item in result["outputs"]:
        if item.get("candidate", True):
            raise MailError("gmail.unapproved_output")
        kind = item["type"]
        if kind not in {"png", "xlsx"}:
            continue
        expected = {"png": "chart", "xlsx": "export_excel"}[kind]
        if item["tool"] != expected:
            raise MailError("gmail.unapproved_output")
        record, data = store.read(run, UUID(item["artifact_id"]))
        if record.kind != "verified" or record.file_type != kind:
            raise MailError("gmail.unapproved_output")
        total += len(data)
        if total > 16 * 1024 * 1024:
            raise MailError("gmail.reply_too_large")
        files.append((f"result-{len(files) + 1}.{kind}", data))
    text = (
        _checked(store, run, result, question)
        if result.get("rule")
        else _summary(result["outputs"])
    )
    if files:
        text = (text + "\n\n" if text else "") + "I've attached the requested results."
    if not text:
        raise MailError("gmail.result_needs_review")
    return Answer(text, tuple(files))


def answer(store: ArtifactStore, run: UUID, question: str) -> Answer:
    # Status reads existing checkpoints and verifies outputs, without executing steps.
    result = asyncio.run(
        invoke(ExecutionService(store, DockerSandbox()), None, run_id=run)
    )
    return compose(store, run, result, question)
