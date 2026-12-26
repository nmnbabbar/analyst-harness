"""Validate the independent checker's bounded response before publication."""

from pydantic import BaseModel, ConfigDict, Field

from analyst.checks.policy import RETRYABLE, Rule
from analyst.sandbox.protocol import split_reply
from analyst.tools.results import Summary

INPUT_ERRORS = {
    "invalid_daily_input",
    "date_coverage",
    "invalid_column",
    "invalid_numbers",
    "empty_values",
    "invalid_input",
}


class Point(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    count: int
    baseline: int | None
    threshold: int | None
    flag: bool | None


class Spikes(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    rows: int = Field(ge=8, le=100000)
    eligible: int
    alerts: int
    first: str
    last: str
    examples: list[Point] = Field(max_length=10)
    trend: list[Point] = Field(max_length=28)


class Scalar(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    rows: int = Field(ge=0, le=100000)
    included: int
    value: str = Field(max_length=128)


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    summary: Summary
    facts: Spikes | Scalar


def decode(
    payload: bytes, rule: Rule, limit: int
) -> tuple[str | None, Evidence | None, bytes | None]:
    info, table = split_reply(payload)
    if "error" in info:
        code = info["error"]
        if not isinstance(code, str) or code not in INPUT_ERRORS | RETRYABLE:
            raise ValueError
        return code, None, None
    evidence = Evidence.model_validate(info)
    if (
        not 12 <= len(table) <= limit
        or not table.startswith(b"PAR1")
        or not table.endswith(b"PAR1")
        or isinstance(evidence.facts, Spikes) != (rule.kind == "spikes")
    ):
        raise ValueError
    return None, evidence, table
