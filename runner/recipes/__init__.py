"""Built-in recipes only. Called inside the offline runner."""

import json

import pandas as pd

from . import outputs, tables
from .inputs import InvalidTable, inspect_sheets, read_table
from .reconcile import reconcile

OPERATIONS = {
    "profile_dataset": tables.profile,
    "normalize": tables.normalize,
    "detect_duplicates": tables.detect_duplicates,
    "aggregate": tables.aggregate,
    "compare_periods": tables.compare_periods,
}


def calculate(name, paths, params):
    if name == "reconcile":
        return reconcile(read_table(paths[0]), read_table(paths[1]), **params)
    table = read_table(paths[0], params.pop("sheet", None))
    if name in ("chart", "export_excel"):
        return table
    return OPERATIONS[name](table, **params)


def summary(frame, sheets=None):
    # Keep the preview small even for wide tables and long text cells.
    preview = frame.iloc[:5, :12].copy()
    for name in preview.columns:
        preview[name] = preview[name].map(
            lambda v: v[:100] if isinstance(v, str) else v
        )
    result = {
        "rows": len(frame),
        "columns": list(frame.columns),
        "preview": json.loads(preview.to_json(orient="records", date_format="iso")),
    }
    if sheets is not None:
        result["sheets"] = sheets
    header = json.dumps(result, ensure_ascii=False).encode()
    if len(header) > 32768:
        raise InvalidTable("Result headers exceed the preview limit")
    return header


def run(directory):
    request = json.loads((directory / "task.json").read_bytes())
    name = request["name"]
    if name == "_validate":
        # Internal only. This operation is absent from the public tool registry.
        from .validation import validate

        return validate(directory, request["rule"])
    params = request["args"].copy()
    paths = sorted(directory.glob("data*"))
    try:
        sheets = None
        if name == "inspect_file":
            # Keep exact headers separate from the short human-readable preview.
            sheets = inspect_sheets(paths[0])
            frame = pd.DataFrame(
                [
                    {
                        "sheet": s["sheet"],
                        "rows": s["rows"],
                        "columns": len(s["columns"]),
                        "headers": ", ".join(s["columns"]),
                    }
                    for s in sheets
                ]
            )
        else:
            frame = calculate(name, paths, params)
        if name == "chart":
            data = outputs.chart(frame, **params)
        elif name == "export_excel":
            data = outputs.workbook(frame)
        else:
            data = outputs.parquet(frame)
        return summary(frame, sheets) + b"\n" + data
    except InvalidTable as exc:
        message = str(exc)
    except KeyError:
        message = "Check column names"
    except (ValueError, TypeError, OverflowError):
        message = "Check input format and column types"
    # Never include exception text from third-party parsers in the response.
    return json.dumps({"error": message}).encode() + b"\n"
