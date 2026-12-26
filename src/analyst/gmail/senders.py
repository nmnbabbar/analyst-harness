"""Local sender policy. Gmail discovery records alone never authorize a run."""

import re
import time
from email.headerregistry import HeaderRegistry
from pathlib import Path

from analyst.gmail.auth import MailError, mailbox_key
from analyst.storage.db import connect

# No wildcard rules, display names, groups or ambiguous quoted addresses in the DB.
LOCAL = re.compile(r"[A-Za-z0-9_+%-]+(?:\.[A-Za-z0-9_+%-]+)*")
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def address_key(value: str) -> str:
    local, _, domain = value.strip().partition("@")
    domain = domain.lower()
    if (
        not value.isascii()
        or len(value) > 254
        or len(local) > 64
        or not LOCAL.fullmatch(local)
        or "." not in domain
        or not all(LABEL.fullmatch(label) for label in domain.split("."))
    ):
        raise MailError("gmail.invalid_address")
    if domain == "gmail.com":
        local = local.lower()
    return f"{local}@{domain}"


def approved(path: Path, mailbox: str) -> list[str]:
    with connect(path) as db:
        rows = db.execute(
            "SELECT address FROM gmail_approved_senders WHERE mailbox=? ORDER BY address",
            (mailbox,),
        )
        return [row[0] for row in rows]


def change(path: Path, mailbox: str, value: str, *, allow: bool) -> bool:
    address = address_key(value)
    with connect(path) as db:
        if allow:
            if mailbox_key(address) == mailbox:
                raise MailError("gmail.self_sender")
            result = db.execute(
                """INSERT INTO gmail_approved_senders(mailbox,address,approved_ms)
                   VALUES(?,?,?) ON CONFLICT(mailbox,address) DO NOTHING""",
                (mailbox, address, time.time_ns() // 1_000_000),
            )
        else:
            result = db.execute(
                "DELETE FROM gmail_approved_senders WHERE mailbox=? AND address=?",
                (mailbox, address),
            )
        return bool(result.rowcount)


def _from_address(raw: str) -> str | None:
    try:
        header = HeaderRegistry()("From", raw)
        if (
            header.defects
            or len(header.addresses) != 1
            or any(g.display_name is not None for g in header.groups)
        ):
            return None
        return address_key(header.addresses[0].addr_spec)
    except Exception:
        # Malformed untrusted headers must not stop the polling loop.
        return None


def _authenticated(results: str, address: str) -> bool:
    # Direct delivery only. Reject ambiguous results and ignore ARC/quoted content.
    server, *clauses = results.split(";")
    if server.strip().lower() != "mx.google.com":
        return False
    expected = {
        "spf": ("smtp.mailfrom", address),
        "dmarc": ("header.from", address.split("@")[1]),
    }
    seen = set()
    for clause in clauses:
        # Remove simple diagnostic comments before looking for result properties.
        parts = re.sub(r"\([^()]*\)", " ", clause).split()
        if not parts:
            continue
        method, _, status = parts[0].lower().partition("=")
        if method not in expected:
            continue
        key, wanted = expected[method]
        values = [
            p.split("=", 1)[1] for p in parts[1:] if p.lower().startswith(key + "=")
        ]
        if method in seen or status != "pass" or len(values) != 1:
            return False
        try:
            actual = address_key(values[0]) if method == "spf" else values[0].lower()
        except MailError:
            return False
        if actual != wanted:
            return False
        seen.add(method)
    return seen == expected.keys()


def sender(headers: list[dict]) -> str | None:
    fields = {}
    for header in headers:
        name = header["name"].lower()
        value = re.sub(r"\r?\n[ \t]+", " ", header["value"]).strip()
        if name in fields or "\r" in value or "\n" in value:
            return None
        fields[name] = value
    if fields.get("auto-submitted", "no").lower() != "no" or "list-id" in fields:
        return None
    if fields.get("precedence", "").lower() in {"bulk", "list", "junk"}:
        return None
    address = _from_address(fields.get("from", ""))
    if not address or fields.get("return-path", "").lower() != f"<{address.lower()}>":
        return None
    if not _authenticated(fields.get("authentication-results", ""), address):
        return None
    return address
