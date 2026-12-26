from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]


class PlanStep(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: Name
    tool: Name
    inputs: list[Name]
    args: dict[str, JsonValue]
    output: Name
    columns: list[str] = Field(default_factory=list)
    grain: list[str] = Field(default_factory=list)


class AnalysisPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    objective: str = Field(min_length=1)
    assumptions: list[str] = Field(default_factory=list)
    steps: list[PlanStep] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def check_ids(self) -> "AnalysisPlan":
        if len({step.id for step in self.steps}) != len(self.steps):
            raise ValueError("Step IDs must be unique")
        return self

    def check_inputs(self, available: set[str]) -> None:
        """Check against the caller's authorized names before executing a plan."""
        names = available.copy()
        for step in self.steps:
            if not names.issuperset(step.inputs):
                raise ValueError(f"Unknown input in step {step.id}")
            if step.output in names:
                raise ValueError(f"Output already exists in step {step.id}")
            names.add(step.output)
