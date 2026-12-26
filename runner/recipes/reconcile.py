"""Match invoice balances without duplicating an invoice for each payment."""

from decimal import Decimal, InvalidOperation

import pandas as pd

from .inputs import InvalidTable


def cents(value):
    try:
        amount = Decimal(str(value))
        if (
            not amount.is_finite()
            or abs(amount) > Decimal("100000000000")
            or amount.as_tuple().exponent < -2
        ):
            raise InvalidTable("Use amounts with at most two decimal places")
        return int(amount * 100)
    except InvalidOperation as exc:
        raise InvalidTable("Expected valid monetary amounts") from exc


def reconcile(invoices, payments, key, billed, paid):
    for table in (invoices, payments):
        if table[key].isna().any():
            raise InvalidTable("Each row needs an invoice key")
    if invoices[key].duplicated().any():
        raise InvalidTable("Invoice keys must be unique")
    # Add amounts in integer cents. Only convert for presentation.
    charges = dict(zip(invoices[key], invoices[billed].map(cents), strict=True))
    receipts = {}
    for identity, value in zip(payments[key], payments[paid], strict=True):
        receipts[identity] = receipts.get(identity, 0) + cents(value)
    rows = []
    for identity in dict.fromkeys([*charges, *receipts]):
        due = charges.get(identity)
        received = receipts.get(identity, 0)
        balance = None if due is None else due - received
        if balance is None:
            status = "unmatched_payment"
        elif balance > 0:
            status = "outstanding"
        elif balance < 0:
            status = "overpaid"
        else:
            status = "settled"
        rows.append(
            {
                "invoice_id": identity,
                "billed": None if due is None else due / 100,
                "paid": received / 100,
                "balance": None if balance is None else balance / 100,
                "status": status,
            }
        )
    if not rows:
        raise InvalidTable("No invoices or payments found")
    return pd.DataFrame(rows)
