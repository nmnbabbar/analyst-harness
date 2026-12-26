from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, NonNegativeInt


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    created_at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))


class Run(Record):
    run_id: UUID = Field(default_factory=uuid4)
    status: Literal["pending", "running", "completed", "failed"] = "pending"


class Artifact(Record):
    artifact_id: UUID = Field(default_factory=uuid4)
    run_id: UUID
    kind: Literal["input", "candidate", "verified"]
    file_type: Literal["csv", "xlsx", "parquet", "png", "py", "sql", "json"]
    size_bytes: NonNegativeInt
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
