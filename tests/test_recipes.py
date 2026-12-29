"""Exercise the real built-in calculations with synthetic files only.

The test adapter replaces Docker transport. It never runs a supplied script.
"""

import asyncio
from io import BytesIO

import pytest

from analyst.sandbox.docker import DockerSandbox, read_frame
from runner.entrypoint import write_recipe

pd = pytest.importorskip("pandas")
pytest.importorskip("pyarrow")
pytest.importorskip("matplotlib")
excel = pytest.importorskip("openpyxl")


@pytest.fixture
def recipes(tmp_path, monkeypatch, work):
    monkeypatch.setenv("ANALYST_DATA_DIR", str(tmp_path))

    async def trusted_recipe(self, directory, seconds, limit):
        assert (directory / "task.json").is_file()
        output = BytesIO()
        write_recipe(directory, output)
        stream = asyncio.StreamReader()
        stream.feed_data(output.getvalue())
        stream.feed_eof()
        return await read_frame(stream, limit, recipe=True)

    monkeypatch.setattr(DockerSandbox, "execute", trusted_recipe)
    return work


def test_ticket_chain(recipes, tmp_path):
    item = recipes.ingest("examples/tickets.csv")
    run_id = item["run_id"]
    source = item["artifact_id"]
    profile = recipes.tool("profile_dataset", run_id, source)
    assert profile["summary"]["preview"][1]["distinct"] == 3
    table = recipes.tool("normalize", run_id, source)["artifact_id"]
    total = recipes.tool("aggregate", run_id, table, column="count", operation="sum")
    assert total["summary"]["preview"] == [{"sum_count": 131}]
    chart = tmp_path / "chart.png"
    recipes.tool("chart", run_id, table, kind="line", x="date", y="count", save=chart)
    assert chart.read_bytes().startswith(b"\x89PNG")
    output = tmp_path / "total.xlsx"
    recipes.tool("export_excel", run_id, total["artifact_id"], save=output)
    assert excel.load_workbook(output).active["A2"].value == 131


def test_exact_sheet_headers_separate_from_preview(recipes, tmp_path):
    book = excel.Workbook()
    book.active.append(["=1+1", "value"])
    label = "long, label" * 12
    for i in range(6):
        sheet = book.create_sheet(f"sheet{i}")
        sheet.append([label, "count"])
        sheet.append(["private cell", 1])
    path = tmp_path / "wide.xlsx"
    book.save(path)
    record = recipes.ingest(path)
    summary = recipes.tool("inspect_file", record["run_id"], record["artifact_id"])[
        "summary"
    ]
    assert len(summary["preview"]) == 5
    assert len(summary["sheets"]) == 7
    assert summary["sheets"][-1]["columns"] == [label, "count"]
    assert "private cell" not in str(summary)
    assert "=1+1" not in str(summary)


def test_excel_sheet_selection(recipes, tmp_path):
    path = tmp_path / "source.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        pd.DataFrame({"count": [30, 31]}).to_excel(
            writer, sheet_name="Daily", index=False
        )
        pd.DataFrame({"count": [61]}).to_excel(writer, sheet_name="Totals", index=False)
    item = recipes.ingest(path)
    ids = (item["run_id"], item["artifact_id"])
    report = recipes.tool("inspect_file", *ids)
    assert [row["rows"] for row in report["summary"]["preview"]] == [2, 1]
    assert recipes.tool("normalize", *ids)["error_code"] == "invalid_arguments"
    assert recipes.tool("normalize", *ids, sheet="Daily")["summary"]["rows"] == 2


def test_clean_and_export(recipes, tmp_path):
    path = tmp_path / "contacts.csv"
    path.write_text("id,email\n001, A \n001,A\nNA,=1+1\n002,\n")
    item = recipes.ingest(path)
    run_id = item["run_id"]
    dupe = recipes.tool("detect_duplicates", run_id, item["artifact_id"], keys=["id"])
    assert dupe["summary"]["rows"] == 2
    clean = recipes.tool("normalize", run_id, item["artifact_id"], drop_duplicates=True)
    assert clean["summary"]["rows"] == 3
    output = tmp_path / "contacts.xlsx"
    recipes.tool("export_excel", run_id, clean["artifact_id"], save=output)
    sheet = excel.load_workbook(output).active
    assert sheet["A2"].value == "001"
    assert sheet["A3"].value == "NA"
    assert sheet["B3"].data_type == "s"


def test_reconciliation(recipes, tmp_path):
    source = tmp_path / "invoices.csv"
    source.write_text("ID,bill\nA,100\nB,50\nC,80\n")
    first = recipes.ingest(source)
    source.write_text("ID,paid\nA,40\nA,60\nB,20\nD,10\n")
    second = recipes.ingest(source, run=first["run_id"])
    result = recipes.tool(
        "reconcile",
        first["run_id"],
        first["artifact_id"],
        second["artifact_id"],
        key="ID",
        billed="bill",
        paid="paid",
    )
    rows = result["summary"]["preview"]
    assert [row["balance"] for row in rows] == [0, 30, 80, None]
    assert rows[-1]["status"] == "unmatched_payment"


def test_compare_and_group(recipes, tmp_path):
    source = tmp_path / "sales.csv"
    source.write_text("month,value\nJan,0\nFeb,2\nFeb,3\nMar,\n")
    item = recipes.ingest(source)
    ids = (item["run_id"], item["artifact_id"])
    result = recipes.tool(
        "compare_periods",
        *ids,
        column="value",
        period="month",
        previous="Jan",
        current="Feb",
    )
    row = result["summary"]["preview"][0]
    assert row["change"] == 5 and row["change_pct"] is None
    groups = recipes.tool(
        "aggregate", *ids, group_by=["month"], operation="sum", column="value"
    )
    assert groups["summary"]["preview"][-1]["sum_value"] is None


def test_excel_formulas_require_review(recipes, tmp_path):
    source = tmp_path / "formula.xlsx"
    book = excel.Workbook()
    book.active.append(["total"])
    book.active.append(["=1+2"])
    book.save(source)
    item = recipes.ingest(source)
    args = (item["run_id"], item["artifact_id"])
    outcome = recipes.tool("profile_dataset", *args)
    assert "formulas" in outcome["detail"]


def test_duplicate_invoice_rejected(recipes, tmp_path):
    path = tmp_path / "invoices.csv"
    path.write_text("id,amount\n001,10\n001,20\n")
    record = recipes.ingest(path)
    artifact = record["artifact_id"]
    result = recipes.tool(
        "reconcile",
        record["run_id"],
        artifact,
        artifact,
        key="id",
        billed="amount",
        paid="amount",
    )
    assert "unique" in result["detail"]


def test_ambiguous_headers_rejected(recipes, tmp_path):
    path = tmp_path / "input.csv"
    path.write_text("id,id\n1,2\n")
    record = recipes.ingest(path)
    result = recipes.tool("normalize", record["run_id"], record["artifact_id"])
    assert "headers" in result["detail"]


def test_normal_period_change(recipes, tmp_path):
    source = tmp_path / "totals.csv"
    source.write_text("period,amount\nQ2,100\nQ3,80\n")
    item = recipes.ingest(source)
    result = recipes.tool(
        "compare_periods",
        item["run_id"],
        item["artifact_id"],
        column="amount",
        period="period",
        previous="Q2",
        current="Q3",
    )
    assert result["summary"]["preview"][0]["change_pct"] == -20
