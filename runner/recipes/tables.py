"""Operations on one table. Preserve missing values unless a rule says otherwise."""

import numpy as np
import pandas as pd

from .inputs import InvalidTable


def numbers(series):
    values = pd.to_numeric(series, errors="raise")
    if not np.isfinite(values.dropna()).all():
        raise InvalidTable("Expected finite numbers")
    # Pandas can wrap a fixed-width integer sum. Reject totals outside the
    # safe range before grouping rather than publishing a plausible wrong number.
    if (
        pd.api.types.is_integer_dtype(values)
        and sum(abs(int(x)) for x in values) > 2**63 - 1
    ):
        raise InvalidTable("Numeric range exceeds a 64-bit total")
    return values


def infer_kind(values):
    # Report likely types without changing account numbers or dates in the source.
    sample = values.dropna().astype(str)
    if sample.empty:
        return "empty"
    if sample.str.fullmatch(r"0[0-9]+").any():
        return "text"
    if pd.to_numeric(sample, errors="coerce").notna().all():
        return "number"
    if (
        sample.str.match(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}").all()
        and pd.to_datetime(sample, errors="coerce", format="ISO8601").notna().all()
    ):
        return "date"
    return "text"


def profile(table):
    return pd.DataFrame(
        [
            {
                "column": name,
                "rows": len(table),
                "missing": int(values.isna().sum()),
                "distinct": values.nunique(),
                "inferred_type": infer_kind(values),
            }
            for name, values in table.items()
        ]
    )


def normalize(table, drop_duplicates):
    for name in table.select_dtypes(include=["object", "string"]):
        table[name] = table[name].map(lambda v: v.strip() if isinstance(v, str) else v)
    table = table.replace("", None).dropna(how="all")
    if drop_duplicates:
        table = table.drop_duplicates()
    return table.reset_index(drop=True)


def detect_duplicates(table, keys):
    # Missing keys do not establish that two people or records are identical.
    complete = table.dropna(subset=keys)
    return complete[complete.duplicated(subset=keys, keep=False)]


def aggregate(table, column, operation, group_by):
    if len(set(group_by)) != len(group_by) or column in group_by:
        raise InvalidTable("Use distinct grouping and value columns")
    if operation != "count":
        table[column] = numbers(table[column])
    values = (
        table.groupby(group_by, dropna=False)[column] if group_by else table[column]
    )
    # An all-missing group has no known sum.
    result = values.sum(min_count=1) if operation == "sum" else values.agg(operation)
    label = f"{operation}_{column}"
    if label in group_by:
        raise InvalidTable("Result name conflicts with grouping column")
    if group_by:
        return result.rename(label).reset_index()
    return pd.DataFrame([{label: result}])


def compare_periods(table, period, column, previous, current):
    values = numbers(table[column])
    labels = table[period].astype("string")

    def total(label):
        subset = values[labels == label]
        if subset.empty or subset.isna().any():
            raise InvalidTable("Each period needs complete values")
        return subset.sum().item()

    before, after = total(previous), total(current)
    delta = after - before
    return pd.DataFrame(
        [
            {
                "previous": previous,
                "current": current,
                "previous_total": before,
                "current_total": after,
                "change": delta,
                "change_pct": 100 * delta / before if before else None,
            }
        ]
    )
