"""One event schema for the local terminal and structured log consumers."""

import json
import logging
import re
import sys
from datetime import UTC, datetime
from time import monotonic
from uuid import UUID

log = logging.getLogger("analyst")
IDS = {
    "run_id": "run",
    "conversation_id": "chat",
    "parent_run_id": "parent",
    "artifact_id": "file",
}
COUNTS = (
    "version",
    "inputs",
    "outputs",
    "call",
    "steps",
    "step",
    "bytes",
    "ready",
    "waiting",
    "rejected",
    "status",
    "duration_ms",
)
LABELS = ("channel", "tool", "kind", "reason", "error_type")


def elapsed(start: float) -> int:
    return round((monotonic() - start) * 1000)


def trace(event: str, *, level: int = logging.INFO, **fields) -> None:
    """Call only with fixed event names and internal metadata."""
    log.log(level, event, extra=fields)


def metadata(record: logging.LogRecord) -> dict:
    fields = {}
    for field in IDS:
        value = getattr(record, field, None)
        if value is not None:
            try:
                fields[field] = str(UUID(str(value)))
            except ValueError:
                pass
    for field in COUNTS:
        value = getattr(record, field, None)
        if isinstance(value, int):
            fields[field] = value
    for field in LABELS:
        value = getattr(record, field, None)
        if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_]{1,48}", value):
            fields[field] = value
    return fields


class EventFormatter(logging.Formatter):
    """Exclude unrecognized fields, interpolation arguments and exception text."""

    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(
            {
                "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
                "level": record.levelname,
                "event": record.msg,
                **metadata(record),
            }
        )


class TerminalFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        stamp = datetime.fromtimestamp(record.created).strftime("%H:%M:%S.%f")[:-3]
        area, _, event = str(record.msg).partition(".")
        fields = metadata(record)
        action = event.replace("_", " ").capitalize()
        parts = [f"{stamp}  {record.levelname:<7}  {area.upper():<9}  {action:<12}"]
        for field, label in IDS.items():
            if field in fields:
                parts.append(f"{label} {fields.pop(field)[:8]}")
        duration = fields.pop("duration_ms", None)
        status = fields.pop("status", None)
        if status is not None:
            parts.append(f"HTTP {status}")
        for name, value in fields.items():
            if name == "bytes":
                parts.append(f"{value:,} B")
            elif name in {"kind", "channel", "tool"}:
                parts.append(value)
            else:
                parts.append(f"{name.replace('_', ' ')} {value}")
        if duration is not None:
            parts.append(
                f"{duration} ms" if duration < 1000 else f"{duration / 1000:.2f} s"
            )
        return " | ".join(parts).rstrip()


def configure_logging(level: str, format_name: str = "terminal") -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        EventFormatter() if format_name == "json" else TerminalFormatter()
    )
    log.handlers = [handler]
    log.propagate = False
    log.setLevel(level)
