"""The host validates these fields before it creates an execution attempt."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Column = Annotated[str, StringConstraints(min_length=1, max_length=256, pattern=r"\S")]


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Table(Arguments):
    # A missing sheet is safe only when the workbook contains a single sheet.
    sheet: Column | None = None


class Normalize(Table):
    drop_duplicates: bool = False


class Duplicates(Table):
    keys: list[Column] = Field(min_length=1, max_length=16)


class Aggregate(Table):
    column: Column
    operation: Literal["sum", "mean", "median", "min", "max", "count"]
    group_by: list[Column] = Field(default_factory=list, max_length=8)


class Compare(Table):
    period: Column
    column: Column
    previous: Column
    current: Column

    @model_validator(mode="after")
    def distinct_periods(self):
        if self.previous == self.current:
            raise ValueError("Choose two different periods")
        return self


class Reconcile(Arguments):
    key: Column
    billed: Column
    paid: Column


class Chart(Table):
    kind: Literal["line", "bar"]
    x: Column
    y: Column
    title: Column | None = None


class Script(Arguments):
    source: str = Field(min_length=1, max_length=65536)
