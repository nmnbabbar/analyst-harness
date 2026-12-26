"""Read bounded rectangular tables inside the container."""

from pathlib import Path
from zipfile import BadZipFile, ZipFile

import pandas as pd
from openpyxl import load_workbook

MAX_ROWS = 100_000
MAX_COLUMNS = 256


class InvalidTable(ValueError):
    """A short explanation that contains no source data."""


def open_book(path):
    # A small compressed workbook can expand well beyond the input byte limit.
    try:
        with ZipFile(path) as archive:
            if (
                sum(member.file_size for member in archive.infolist())
                > 64 * 1024 * 1024
            ):
                raise InvalidTable("Workbook exceeds the expanded size limit")
        return load_workbook(path, read_only=True, keep_links=False)
    except BadZipFile as exc:
        raise InvalidTable("Expected a valid XLSX workbook") from exc


def read_sheet(sheet):
    if (sheet.max_column or 0) > MAX_COLUMNS or (sheet.max_row or 0) > MAX_ROWS + 1:
        raise InvalidTable("Sheet exceeds row or column limit")
    records = []
    for row in sheet.iter_rows():
        if len(records) > MAX_ROWS or len(row) > MAX_COLUMNS:
            raise InvalidTable("Sheet exceeds row or column limit")
        # A missing formula cache can silently turn a number into a blank.
        if any(cell.data_type in {"f", "e"} for cell in row):
            raise InvalidTable("Resolve formulas and Excel errors before analysis")
        records.append(["" if c.value is None else str(c.value) for c in row])
    return pd.DataFrame(records).fillna("")


def read_table(path: Path, sheet: str | None = None) -> pd.DataFrame:
    """Keep identifiers such as 001 and NA intact until a tool requests numbers."""
    if sheet is not None and path.suffix != ".xlsx":
        raise InvalidTable("Sheet selection requires an Excel file")
    if path.suffix == ".parquet":
        return pd.read_parquet(path)
    if path.suffix == ".csv":
        raw = pd.read_csv(
            path, header=None, dtype=str, keep_default_na=False, nrows=MAX_ROWS + 2
        )
    else:
        book = open_book(path)
        try:
            if sheet is None and len(book.worksheets) != 1:
                raise InvalidTable("Select a worksheet by name")
            if sheet is not None and sheet not in book.sheetnames:
                raise InvalidTable("Unknown worksheet")
            raw = read_sheet(book[sheet] if sheet else book.worksheets[0])
        finally:
            book.close()
    if raw.empty or len(raw) > MAX_ROWS + 1 or len(raw.columns) > MAX_COLUMNS:
        raise InvalidTable("Expected a header and at most 100000 rows and 256 columns")
    # Reading the header as data prevents pandas silently renaming duplicate columns.
    names = [str(value).strip() for value in raw.iloc[0]]
    if (
        not all(names)
        or len(set(names)) != len(names)
        or any(len(n) > 256 for n in names)
    ):
        raise InvalidTable("Use unique nonempty headers up to 256 characters")
    table = raw.iloc[1:].reset_index(drop=True)
    table.columns = names
    return table.replace(r"^\s*$", None, regex=True)


def inspect_sheets(path):
    """Allow discovery even when another sheet is blank or has formulas."""
    if path.suffix != ".xlsx":
        table = read_table(path)
        return [{"sheet": "data", "rows": len(table), "columns": list(table.columns)}]
    book = open_book(path)
    try:
        if not 1 <= len(book.worksheets) <= 32:
            raise InvalidTable("Expected 1 to 32 worksheets")
        rows = []
        for sheet in book.worksheets:
            if (sheet.max_column or 0) > MAX_COLUMNS:
                raise InvalidTable("Sheet exceeds column limit")
            headers = next(
                sheet.iter_rows(
                    max_row=1,
                    max_col=min(sheet.max_column or MAX_COLUMNS, MAX_COLUMNS),
                ),
                (),
            )
            rows.append(
                {
                    "sheet": sheet.title,
                    "rows": max(0, (sheet.max_row or 1) - 1),
                    # Formula source must never become a column label in a prompt.
                    "columns": [
                        str(cell.value).strip()
                        if cell.value is not None and cell.data_type not in {"f", "e"}
                        else ""
                        for cell in headers
                    ],
                }
            )
        return rows
    finally:
        book.close()
