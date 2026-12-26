"""Decode the small metadata header separately from the binary result."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from analyst.sandbox.docker import SandboxError
from analyst.sandbox.protocol import split_reply


class RecipeRejected(Exception):
    """A bounded error from a built-in recipe."""


class Sheet(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sheet: str
    rows: int = Field(ge=0)
    columns: list[str] = Field(max_length=256)


class Summary(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    rows: int = Field(ge=0, le=100000)
    columns: list[str] = Field(max_length=256)
    sheets: list[Sheet] | None = Field(default=None, max_length=32)
    preview: list[dict[str, str | int | float | bool | None]] = Field(max_length=5)


class ToolResult(BaseModel):
    attempt_id: UUID
    artifact_id: UUID
    file_type: Literal["parquet", "png", "xlsx"]
    duration_ms: int
    summary: Summary


@dataclass(frozen=True)
class Output:
    data: bytes
    summary: Summary


def unpack(payload: bytes, kind: str, limit: int) -> Output:
    try:
        fields, data = split_reply(payload)
        if "error" in fields:
            raise RecipeRejected(str(fields["error"])[:200])
        summary = Summary.model_validate(fields)
    except (ValueError, RecursionError) as exc:
        raise SandboxError("invalid_output") from exc
    valid = {
        "parquet": data.startswith(b"PAR1") and data.endswith(b"PAR1"),
        "png": data.startswith(b"\x89PNG\r\n\x1a\n"),
        "xlsx": data.startswith(b"PK\x03\x04"),
    }
    if not valid[kind] or not 12 <= len(data) <= limit:
        raise SandboxError("invalid_output")
    return Output(data, summary)
