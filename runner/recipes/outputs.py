"""Serialize results in the isolated process and check they can be read back."""

from io import BytesIO

import numpy as np
import pandas as pd

from .inputs import MAX_COLUMNS, MAX_ROWS, InvalidTable
from .tables import numbers


def parquet(table):
    if len(table) > MAX_ROWS or not 1 <= len(table.columns) <= MAX_COLUMNS:
        raise InvalidTable("Result exceeds table limits")
    data = table.to_parquet(index=False)
    restored = pd.read_parquet(BytesIO(data))
    # A structural check permits the next recipe to read the table.
    # Business rules such as the correct denominator need separate checks.
    if not restored.equals(table.reset_index(drop=True)):
        raise InvalidTable("Failed to read the saved table")
    return data


def chart(table, kind, x, y, title):
    from matplotlib.figure import Figure
    from matplotlib.ticker import MaxNLocator
    from PIL import Image

    if not 1 <= len(table) <= 500 or table[[x, y]].isna().any().any():
        raise InvalidTable("Charts need 1 to 500 rows with complete values")
    values = numbers(table[y])
    labels = table[x].astype(str).tolist()
    if any(len(label) > 60 for label in labels):
        raise InvalidTable("Chart labels must be 60 characters or shorter")
    figure = Figure(figsize=(9, 4.8), dpi=120, layout="constrained")
    axes = figure.subplots()
    positions = range(len(table))
    if kind == "line":
        axes.plot(
            positions,
            values,
            color="#176a86",
            linewidth=2,
            marker="o" if len(table) <= 30 else None,
        )
    else:
        axes.bar(positions, values, color="#176a86")
    step = max(1, (len(table) + 9) // 10)
    axes.set_xticks(
        list(positions)[::step],
        labels[::step],
        rotation=30,
        ha="right",
        parse_math=False,
    )
    axes.set_title(title or f"{y} by {x}", loc="left", parse_math=False)
    axes.set_ylabel(y, parse_math=False)
    axes.yaxis.set_major_locator(MaxNLocator(nbins=6))
    axes.spines[["top", "right"]].set_visible(False)
    axes.set_axisbelow(True)
    axes.grid(axis="y", alpha=0.2)
    buffer = BytesIO()
    figure.savefig(buffer, format="png")
    buffer.seek(0)
    with Image.open(buffer) as image:
        image.verify()
    return buffer.getvalue()


def workbook(table):
    from openpyxl import Workbook, load_workbook
    from openpyxl.utils import get_column_letter

    book = Workbook()
    sheet = book.active
    sheet.title = "Analysis"
    sheet.freeze_panes = "A2"

    def append(row, values):
        for index, value in enumerate(values, 1):
            if pd.isna(value):
                continue
            # Excel otherwise writes pandas nullable booleans as 0 and 1.
            if isinstance(value, np.bool_):
                value = bool(value)
            if isinstance(value, str) and len(value) > 32767:
                raise InvalidTable("Cell exceeds Excel size limit")
            cell = sheet.cell(row, index, value)
            # Spreadsheet applications can interpret text starting with '=' as a formula.
            if isinstance(value, str):
                cell.data_type = "s"

    append(1, table.columns)
    for row, values in enumerate(table.itertuples(index=False, name=None), start=2):
        append(row, values)
    sheet.auto_filter.ref = sheet.dimensions
    for index, column in enumerate(table.columns, 1):
        sheet.column_dimensions[get_column_letter(index)].width = min(
            48, max(14, len(column) + 4)
        )
    output = BytesIO()
    book.save(output)
    output.seek(0)
    check = load_workbook(output, read_only=True)
    try:
        if check.active.max_column != len(table.columns):
            raise InvalidTable("Excel column check failed")
    finally:
        check.close()
    return output.getvalue()
