from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt


class ExecutionRequest(BaseModel):
    """Internal request prepared by the dispatcher after policy validation."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    run_id: UUID
    attempt_id: UUID
    input_ids: tuple[UUID, ...] = Field(min_length=1, max_length=8)
    code_id: UUID
    timeout_seconds: int = Field(default=30, ge=1, le=30)


class ExecutionResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    attempt_id: UUID
    duration_ms: NonNegativeInt
    candidate_id: UUID


class ExecutionFailure(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    attempt_id: UUID
    detail: str | None = None
    error_code: Literal[
        "timeout",
        "execution_error",
        "invalid_output",
        "unavailable",
        "invalid_arguments",
    ]
