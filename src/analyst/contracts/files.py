"""Validate untrusted file envelopes. Spreadsheet execution stays in Docker."""

import csv
import io
import re
import zlib
from pathlib import PurePosixPath
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile


class Rejected(Exception):
    """A fixed, non-sensitive intake reason."""


def file_type(name: str, mime: str) -> str:
    if not name or len(name) > 255 or re.search(r"[\\/:\x00-\x1f\x7f]", name):
        raise Rejected("invalid_filename")
    ext = PurePosixPath(name).suffix.lower()
    types = {
        ".csv": {
            "text/csv",
            "text/plain",
            "application/csv",
            "application/vnd.ms-excel",
        },
        ".xlsx": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
    }
    if ext not in types or mime not in types[ext] | {"application/octet-stream"}:
        raise Rejected("unsupported_file")
    return ext[1:]


def validate(kind: str, data: bytes) -> None:
    if not data:
        raise Rejected("empty_file")
    if kind == "csv":
        _csv(data)
    elif kind == "xlsx":
        _workbook(data)
    else:
        raise Rejected("unsupported_file")


def _csv(data: bytes) -> None:
    try:
        text = data.decode("utf-8-sig")
        if "\0" in text:
            raise Rejected("invalid_csv")
        rows = csv.reader(io.StringIO(text, newline=""), strict=True)
        header = [v.strip() for v in next(rows)]
        if (
            not 1 <= len(header) <= 256
            or len(set(header)) != len(header)
            or any(not 1 <= len(v) <= 256 for v in header)
        ):
            raise Rejected("invalid_csv")
        count = 0
        for row in rows:
            if not row:
                continue
            count += 1
            if count > 100000 or len(row) != len(header):
                raise Rejected("invalid_csv")
        if not count:
            raise Rejected("invalid_csv")
    except (UnicodeError, csv.Error, StopIteration):
        raise Rejected("invalid_csv") from None


def _workbook(data: bytes) -> None:
    if not data.startswith(b"PK\x03\x04"):
        raise Rejected("invalid_xlsx")
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if (
                len(entries) > 4096
                or sum(m.file_size for m in entries) > 64 * 1024 * 1024
            ):
                raise Rejected("workbook_limit")
            names = set()
            for entry in entries:
                name = entry.filename.lower()
                if (
                    name in names
                    or name.startswith(
                        (
                            "/",
                            "xl/externallinks/",
                            "xl/embeddings/",
                            "xl/activex/",
                            "xl/macrosheets/",
                        )
                    )
                    or ".." in name.split("/")
                    or "\\" in name
                    or ":" in name
                    or entry.flag_bits & 1
                    or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                    or name.endswith((".bin", ".exe", ".dll", ".vba", ".js"))
                ):
                    raise Rejected("unsafe_xlsx")
                names.add(name)
            if not {
                "[content_types].xml",
                "xl/workbook.xml",
                "_rels/.rels",
            } <= names or not any(
                re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name) for name in names
            ):
                raise Rejected("invalid_xlsx")
            for entry in entries:
                if entry.is_dir():
                    continue
                # Read one bounded member at a time, checking CRC without extracting paths.
                raw = archive.read(entry)
                if entry.filename.lower().endswith((".xml", ".rels")):
                    if re.search(
                        rb"<!DOCTYPE|<!ENTITY|macroEnabled|vbaProject|TargetMode\s*=\s*['\x22]External",
                        raw,
                        re.I,
                    ):
                        raise Rejected("unsafe_xlsx")
    except (BadZipFile, ValueError, RuntimeError, EOFError, OSError, zlib.error):
        raise Rejected("invalid_xlsx") from None
