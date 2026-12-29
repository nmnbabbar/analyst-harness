"""Trusted reference checks. Runs in a fresh offline container without the script."""

import json
import math
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, localcontext
from statistics import median

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .inputs import MAX_ROWS, InvalidTable, read_table
from .outputs import parquet

SPIKE_COLUMNS = ["date", "count", "baseline", "threshold", "flag"]
MAX_DECODED = 32 * 1024 * 1024


class Rejected(Exception):
    """Only fixed error codes can leave the validator."""


def candidate_rows(path, columns, expected_rows):
    # Bound expansion before decoding. Do not use the file's pandas metadata.
    file = pq.ParquetFile(
        path,
        thrift_string_size_limit=262144,
        thrift_container_size_limit=16384,
        arrow_extensions_enabled=False,
    )
    meta = file.metadata
    if (
        meta.num_rows != expected_rows
        or meta.num_rows > MAX_ROWS
        or meta.num_columns != len(columns)
        or meta.num_row_groups > 1024
        or file.schema_arrow.names != columns
    ):
        raise Rejected("wrong_shape")
    for field in file.schema_arrow:
        if not any(
            check(field.type)
            for check in (
                pa.types.is_integer,
                pa.types.is_floating,
                pa.types.is_boolean,
                pa.types.is_string,
                pa.types.is_date,
                pa.types.is_timestamp,
                pa.types.is_null,
            )
        ):
            raise Rejected("wrong_shape")
    if (
        sum(meta.row_group(i).total_byte_size for i in range(meta.num_row_groups))
        > MAX_DECODED
    ):
        raise Rejected("wrong_shape")
    used = 0
    for batch in file.iter_batches(batch_size=512, use_threads=False):
        used += batch.nbytes
        if used > MAX_DECODED:
            raise Rejected("wrong_shape")
        yield from batch.to_pylist()


def day(value):
    if isinstance(value, datetime):
        if value.tzinfo is not None or value != datetime.combine(
            value.date(), datetime.min.time()
        ):
            raise ValueError
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(value.removesuffix(" 00:00:00"))


def daily_values(source):
    if not {"date", "count"}.issubset(source.columns):
        raise Rejected("invalid_daily_input")
    try:
        days = []
        for d, v in source[["date", "count"]].itertuples(index=False, name=None):
            count = Decimal(str(v))
            if (
                not count.is_finite()
                or not 0 <= count <= (2**53 - 1) // 3
                or count != count.to_integral_value()
            ):
                raise ValueError
            days.append((day(d), int(count)))
    except (AttributeError, ValueError, InvalidOperation, TypeError):
        raise Rejected("invalid_daily_input") from None
    days.sort()
    if len(days) < 8 or any(
        (b[0] - a[0]).days != 1 for a, b in zip(days, days[1:], strict=False)
    ):
        raise Rejected("date_coverage")
    return days


def same_number(actual, expected):
    if expected is None:
        return actual is None
    return type(actual) in (int, float) and actual == expected


def spikes(source, path):
    days = daily_values(source)
    rows = candidate_rows(path, SPIKE_COLUMNS, len(days))
    records, alerts = [], []
    # Index only the prior seven days. The input check above rules out gaps.
    for i, ((when, count), proposed) in enumerate(zip(days, rows, strict=True)):
        baseline = median([n for _, n in days[i - 7 : i]]) if i >= 7 else None
        threshold = None if baseline is None else 3 * baseline
        flag = None if threshold is None else count > threshold
        if day(proposed["date"]) != when or not same_number(proposed["count"], count):
            raise Rejected("source_mismatch")
        if not same_number(proposed["baseline"], baseline) or not same_number(
            proposed["threshold"], threshold
        ):
            raise Rejected("baseline_mismatch")
        if proposed["flag"] is not flag:
            raise Rejected("flag_mismatch")
        record = dict(
            date=when.isoformat(),
            count=count,
            baseline=baseline,
            threshold=threshold,
            flag=flag,
        )
        records.append(record)
        if flag:
            alerts.append(record)
    # Rebuild from trusted values. No candidate bytes or extra columns are promoted.
    table = pd.DataFrame(records).astype(
        {"flag": "boolean", "baseline": "Int64", "threshold": "Int64"}
    )
    facts = {
        "rows": len(days),
        "eligible": len(days) - 7,
        "alerts": len(alerts),
        "first": days[0][0].isoformat(),
        "last": days[-1][0].isoformat(),
        "examples": alerts[:10],
        "trend": records[-28:],
    }
    return table, facts


def numeric_values(values):
    if not values:
        raise Rejected("empty_values")
    try:
        numbers = [Decimal(str(value)) for value in values]
    except (InvalidOperation, ValueError):
        raise Rejected("invalid_numbers") from None
    for number in numbers:
        if (
            not number.is_finite()
            or abs(number) > Decimal("1e30")
            or number.as_tuple().exponent < -18
        ):
            raise Rejected("invalid_numbers")
    return numbers


def expected_scalar(values, operation):
    if operation == "count":
        return Decimal(len(values))
    numbers = numeric_values(values)
    match operation:
        case "sum":
            return sum(numbers)
        case "mean":
            return sum(numbers) / len(numbers)
        case "median":
            return median(numbers)
        case "min":
            return min(numbers)
        case "max":
            return max(numbers)
        case _:
            raise Rejected("invalid_column")


def check_scalar(actual, expected):
    if type(actual) not in (int, float) or not math.isfinite(actual):
        raise Rejected("value_mismatch")
    # Whole results must match exactly. Allow rounding only on fractions.
    tolerance = (
        Decimal(0)
        if expected == expected.to_integral_value()
        else abs(expected) * Decimal("1e-12")
    )
    if abs(Decimal(str(actual)) - expected) > tolerance:
        raise Rejected("value_mismatch")


def scalar(source, path, rule):
    column, operation = rule["column"], rule["kind"]
    if column not in source.columns:
        raise Rejected("invalid_column")
    values = source[column].dropna().tolist()
    label = f"{operation}_{column}"
    with localcontext() as ctx:
        ctx.prec = 64
        expected = expected_scalar(values, operation)
        [row] = candidate_rows(path, [label], 1)
        actual = row[label]
        check_scalar(actual, expected)
    return pd.DataFrame([{label: actual}]), {
        "rows": len(source),
        "included": len(values),
        "value": str(actual),
    }


def validate(directory, rule):
    from . import summary

    try:
        source = read_table(next(directory.glob("data0.*")), rule.get("sheet"))
        path = directory / "candidate.parquet"
        table, facts = (
            spikes(source, path)
            if rule["kind"] == "spikes"
            else scalar(source, path, rule)
        )
        # The header and payload use the same framing as other recipes.
        info = {"facts": facts, "summary": json.loads(summary(table))}
        header = json.dumps(info, allow_nan=False).encode()
        if len(header) > 32768:
            raise Rejected("wrong_shape")
        return header + b"\n" + parquet(table)
    except Rejected as exc:
        code = str(exc)
    except InvalidTable:
        code = "invalid_input"
    except (
        ValueError,
        TypeError,
        OSError,
        OverflowError,
        AttributeError,
        pa.ArrowException,
    ):
        code = "invalid_candidate"
    return json.dumps({"error": code}).encode() + b"\n"
