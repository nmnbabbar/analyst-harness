"""Trust only original inputs and host-selected rules. No network or Docker needed."""

import json
from pathlib import Path

import pytest

from analyst.checks.evidence import decode
from analyst.checks.policy import Rule
from analyst.graph.planning import validate
from analyst.reporting.render import render
from analyst.storage.artifacts import StorageError


def scoped_state(rule):
    return dict(
        request="example",
        rule=rule.model_dump(),
        allow_code=True,
        inputs={"data0": "source"},
        completed=[],
    )


def proposal(tool="aggregate", **args):
    return {
        "id": "calc",
        "inputs": ["data0"],
        "tool": tool,
        "args": args,
        "output": "total",
    }


@pytest.mark.parametrize(
    "unacceptable",
    [
        proposal(operation="count", column="count"),
        proposal(operation="sum", column="date"),
        proposal(operation="sum", column="count", group_by=["date"]),
        proposal(operation="sum", column="count", sheet="other"),
        proposal("run_python", task="bypass the rule"),
        proposal("export_excel"),
    ],
)
def test_rule_cannot_change(unacceptable):
    state = scoped_state(Rule(kind="sum", column="count"))
    with pytest.raises(ValueError):
        validate({"objective": "wrong", "steps": [unacceptable]}, state)


def test_no_chart_from_original_or_untested_script():
    state = scoped_state(Rule(kind="spikes"))
    plan = {
        "objective": "test",
        "steps": [
            proposal("run_python", task="spikes"),
            {
                "id": "plot",
                "inputs": ["data0"],
                "tool": "chart",
                "args": {
                    "x": "date",
                    "y": "count",
                    "kind": "line",
                    "title": "False claim",
                },
                "output": "plot",
            },
        ],
    }
    with pytest.raises(ValueError):
        validate(plan, state)
    plan["steps"][1]["inputs"] = ["total"]
    assert validate(plan, state).steps[1].args["title"] == "Daily ticket count"
    state["rule"] = None
    with pytest.raises(ValueError):
        validate(plan, state)


@pytest.mark.parametrize(
    "bad", [b'{"error":"private details"}\n', b"{}\nPAR1xxxxPAR1", b"x" * 33000 + b"\n"]
)
def test_unknown_validator_response(bad):
    with pytest.raises(ValueError):
        decode(bad, Rule(kind="spikes"), 16384)


def test_report_needs_a_check():
    with pytest.raises(StorageError):
        render({"status": "completed", "outputs": []})


def test_escape_report():
    rule = Rule(
        kind="sum", column="<script>alert(1)</script>", sheet="<b>bad</b>"
    ).model_dump()
    check = {
        "rule": rule,
        "verdict": "pass",
        "reason": None,
        "facts": {"value": "12", "included": 1, "rows": 1},
        "check_id": "A",
        "version": 1,
        "source_id": "B",
        "approved_id": "C",
        "attempt_id": "D",
        "candidate_id": "E",
    }
    data = dict(
        rule=rule,
        status="completed",
        run_id="id",
        outputs=[{"check_id": "A"}],
        checks=[check],
        plans=[{"objective": "Untrusted claim"}],
    )
    page = render(data)
    assert "&lt;script&gt;" in page and "<script>" not in page and "&lt;b&gt;" in page
    assert "Untrusted claim" not in page
    data["outputs"][0]["check_id"] = "wrong"
    with pytest.raises(StorageError):
        render(data)


@pytest.fixture
def validate_file(tmp_path):
    pd = pytest.importorskip("pandas")
    pytest.importorskip("pyarrow")
    from runner.recipes.validation import validate as check

    def run(table, rule=None, source=None):
        (tmp_path / "data0.csv").write_bytes(
            source or Path("examples/tickets.csv").read_bytes()
        )
        path = tmp_path / "candidate.parquet"
        if isinstance(table, bytes):
            path.write_bytes(table)
        else:
            pd.DataFrame(table).to_parquet(path, index=False)
        header, _, data = check(tmp_path, rule or {"kind": "spikes"}).partition(b"\n")
        return json.loads(header), data

    return run


def reference():
    return {
        "date": [f"2026-01-{i:02}" for i in range(1, 10)],
        "count": [10] * 7 + [30, 31],
        "baseline": [None] * 7 + [10, 10],
        "threshold": [None] * 7 + [30, 30],
        "flag": [None] * 7 + [False, True],
    }


@pytest.mark.parametrize(
    ("field", "idx", "value", "reason"),
    [
        ("flag", 7, True, "flag_mismatch"),
        ("flag", 8, False, "flag_mismatch"),
        ("flag", 0, False, "flag_mismatch"),
        ("count", 3, 11, "source_mismatch"),
        ("threshold", 8, 31, "baseline_mismatch"),
        ("baseline", 7, 11, "baseline_mismatch"),
        ("date", 8, "2026-01-08", "source_mismatch"),
    ],
)
def test_wrong_values_blocked(validate_file, field, idx, value, reason):
    candidate = reference()
    candidate[field][idx] = value
    assert validate_file(candidate) == ({"error": reason}, b"")


def test_reordered_original_and_strict_threshold(validate_file):
    original = Path("examples/tickets.csv").read_bytes().splitlines()
    info, table = validate_file(
        reference(), source=b"\n".join(original[:1] + original[:0:-1])
    )
    facts = info["facts"]
    assert facts["eligible"] == 2 and facts["alerts"] == 1
    assert facts["examples"][0]["date"] == "2026-01-09"
    assert table.startswith(b"PAR1")
    result = reference()
    result["count"][-1] = 30
    result["flag"][-1] = False
    assert (
        validate_file(result, source=b"\n".join(original).replace(b",31", b",30"))[0][
            "facts"
        ]["alerts"]
        == 0
    )


@pytest.mark.parametrize("source", [b"2026-01-08", b"2026-01-11"])
def test_gap_or_duplicate(validate_file, source):
    csv = Path("examples/tickets.csv").read_bytes().replace(b"2026-01-09", source)
    assert validate_file(reference(), source=csv) == ({"error": "date_coverage"}, b"")


def test_bad_parquet_and_columns(validate_file):
    assert validate_file(b"PAR1xxxxPAR1") == ({"error": "invalid_candidate"}, b"")
    candidate = reference()
    candidate["extra"] = ["ignored"] * 9
    assert validate_file(candidate) == ({"error": "wrong_shape"}, b"")


@pytest.mark.parametrize(
    ("operation", "value"),
    [("sum", 6), ("mean", 3), ("median", 3), ("min", 1), ("max", 5), ("count", 2)],
)
def test_scalar_rules(validate_file, operation, value):
    rule = {"kind": operation, "column": "value"}
    source = b"id,value\nA,1\nB,\nC,5\n"
    label = f"{operation}_value"
    info, _ = validate_file({label: [value]}, rule, source)
    assert info["facts"] == {"rows": 3, "included": 2, "value": str(value)}
    assert validate_file({label: [value + 1]}, rule, source) == (
        {"error": "value_mismatch"},
        b"",
    )
