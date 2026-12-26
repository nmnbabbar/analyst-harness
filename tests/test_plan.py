import pytest
from pydantic import ValidationError

from analyst.contracts.plan import AnalysisPlan, PlanStep


def test_plan_references():
    plan = AnalysisPlan(
        objective="Plot",
        steps=[
            PlanStep(
                id="sum", tool="aggregate", inputs=["daily"], output="total", args={}
            ),
            PlanStep(id="plot", tool="chart", inputs=["total"], output="png", args={}),
        ],
    )
    plan.check_inputs({"daily"})
    with pytest.raises(ValueError, match="Unknown"):
        plan.check_inputs(set())
    with pytest.raises(ValueError, match="already exists"):
        plan.check_inputs({"daily", "total"})


def test_duplicate_step_ids():
    step = PlanStep(id="a", tool="chart", inputs=["daily"], output="png", args={})
    with pytest.raises(ValidationError):
        AnalysisPlan(objective="Plot", steps=[step, step])
