"""The caller selects a rule. A model cannot relax it during a repair."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from analyst.contracts.plan import AnalysisPlan
from analyst.tools.arguments import Column

OPERATIONS = ("sum", "count", "mean", "median", "min", "max", "spikes")
SPIKE_TASK = """Read data0 with date and count columns. Return one row per original day,
sorted by date, with exactly date, count, baseline, threshold, flag in that order.
Use ISO dates, integral numeric counts, and nullable boolean flags.
Baseline is the median of the seven previous consecutive days, excluding today.
Threshold is 3 times baseline. Flag only when count is strictly greater than threshold.
Return null baseline, threshold and flag for the first seven days. Keep every date.
Do not fill missing days. Use pandas nullable boolean for flag in Python."""

RETRYABLE = {
    "wrong_shape",
    "source_mismatch",
    "baseline_mismatch",
    "flag_mismatch",
    "value_mismatch",
    "invalid_candidate",
}


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["sum", "count", "mean", "median", "min", "max", "spikes"]
    column: Column | None = None
    sheet: Column | None = None

    @model_validator(mode="after")
    def validate_scope(self):
        if self.kind == "spikes":
            if self.column or self.sheet:
                raise ValueError("Spikes require a single daily table")
        elif not self.column:
            raise ValueError("Select a column")
        return self

    def instruction(self):
        if self.kind == "spikes":
            return SPIKE_TASK
        return f"Use aggregate with operation {self.kind} on the entire selected column, without grouping."


def check_plan(plan: AnalysisPlan, state: dict):
    """Only a checked table may feed presentation steps. No source substitutions."""
    rule = Rule.model_validate(state["rule"])
    steps = list(plan.steps)
    if state["completed"]:
        output = state["completed"][0]["name"]
    else:
        first = steps.pop(0)
        if first.inputs != ["data0"]:
            raise ValueError("Expected original input")
        if rule.kind == "spikes":
            if first.tool not in {"run_python", "query_files"}:
                raise ValueError("Expected spike calculation")
        elif (
            first.tool != "aggregate"
            or first.args.get("column") != rule.column
            or first.args.get("operation") != rule.kind
            or first.args.get("group_by")
            or first.args.get("sheet") != rule.sheet
        ):
            raise ValueError("Wrong aggregate")
        output = first.output
    for step in steps:
        if (
            step.tool not in {"chart", "export_excel"}
            or step.inputs != [output]
            or step.args.get("sheet")
        ):
            raise ValueError("Expected approved table")
        if step.tool == "chart":
            if (
                rule.kind != "spikes"
                or step.args["x"] != "date"
                or step.args["y"] != "count"
            ):
                raise ValueError("Only chart checked daily counts")
            # The model cannot put a numerical claim into the chart title.
            step.args["title"] = "Daily ticket count"
