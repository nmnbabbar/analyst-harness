"""Plain JSON values for SQLite checkpoints. No clients, secrets, scripts or row previews."""

from typing import TypedDict

MAX_CALLS = 4
MAX_STEPS = 6
MAX_FILES = 8


class State(TypedDict, total=False):
    run_id: str
    request: str
    history: list[dict[str, str]]
    allow_code: bool
    rule: dict | None
    candidate_id: str | None
    inputs: dict[str, str]
    profiles: dict[str, dict]
    question: str | None
    scope_fallback: bool
    answer: str | None
    calls: int
    repaired: bool
    error: str | None
    validation_errors: list[dict]
    revisions: list[dict]
    completed: list[dict]
    pending: dict | None
    status: str


def tables(state: State) -> dict[str, str]:
    """Resolve model aliases only from authorized inputs and successful table steps."""
    result = state["inputs"].copy()
    for item in state["completed"]:
        if item["type"] == "parquet" and not item["candidate"]:
            result[item["name"]] = item["artifact_id"]
    return result


def remaining(state: State) -> list[dict]:
    # A revision replaces only the steps that have not succeeded.
    revision = state["revisions"][-1]
    offset = len(state["completed"]) - revision["start"]
    return revision["plan"]["steps"][offset:]
