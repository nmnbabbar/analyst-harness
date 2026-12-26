"""Thread replies to the authenticated requester. Never copy arbitrary headers."""

import base64
import re
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import make_msgid
from uuid import UUID

from analyst.gmail import outbox
from analyst.gmail.answers import Answer, answer
from analyst.gmail.api import Gmail, SendDeclined, identifier
from analyst.gmail.auth import MailError, mailbox_key
from analyst.gmail.outbox import Request
from analyst.gmail.senders import sender
from analyst.storage.artifacts import ArtifactStore

MESSAGE_ID = re.compile(r"<[^<>\s@]+@[^<>\s@]+>")


def _headers(message: dict) -> dict[str, str]:
    fields = {}
    for header in message.get("payload", {}).get("headers", []):
        key = header["name"].lower()
        value = re.sub(r"\r?\n[ \t]+", " ", header["value"]).strip()
        if key in fields or any(ord(c) < 32 for c in value):
            raise MailError("gmail.ambiguous_header")
        fields[key] = value
    return fields


def original(gmail: Gmail, req: Request) -> dict[str, str]:
    meta = gmail.sender_metadata(req.mid)
    if (
        not meta
        or sender(meta["payload"]["headers"]) != req.recipient
        or int(meta["internalDate"]) < req.approved_ms
    ):
        raise MailError("gmail.sender_changed")
    item = gmail.headers(req.mid, ["Subject", "Message-ID", "References"])
    if item.get("id") != req.mid or item.get("threadId") != req.thread:
        raise MailError("gmail.thread_changed")
    headers = _headers(item)
    if not MESSAGE_ID.fullmatch(headers.get("message-id", "")):
        raise MailError("gmail.invalid_message_id")
    return headers


def encode(
    address: str, req: Request, headers: dict, reply_id: str, content: Answer
) -> str:
    if mailbox_key(address) != req.box:
        raise MailError("gmail.wrong_account")
    msg = EmailMessage(policy=SMTP)
    msg["From"] = address
    msg["To"] = req.recipient
    msg["Subject"] = headers.get("subject", "")
    msg["Message-ID"] = reply_id
    msg["In-Reply-To"] = headers["message-id"]
    refs = [v for v in headers.get("references", "").split() if MESSAGE_ID.fullmatch(v)]
    msg["References"] = " ".join([*refs[-20:], headers["message-id"]])
    msg["Auto-Submitted"] = "auto-replied"
    msg.set_content(content.text)
    for filename, data in content.attachments:
        mime = (
            "image/png"
            if filename.endswith(".png")
            else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        major, minor = mime.split("/")
        msg.add_attachment(data, maintype=major, subtype=minor, filename=filename)
    return base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")


def _find(
    gmail: Gmail, req: Request, reply_id: str, known_id: str | None
) -> str | None:
    if known_id:
        provider_id = known_id
    else:
        matches = gmail.sent_matches(reply_id)
        if not matches:
            return None
        if len(matches) != 1:
            raise MailError("gmail.ambiguous_delivery")
        provider_id = identifier(matches[0]["id"])
    item = gmail.headers(provider_id, ["Message-ID", "To", "Cc", "Bcc", "In-Reply-To"])
    fields = _headers(item)
    parent = gmail.headers(req.mid, ["Message-ID"])
    parent_id = _headers(parent).get("message-id", "")
    if (
        item.get("threadId") != req.thread
        or parent.get("threadId") != req.thread
        or parent.get("id") != req.mid
        or not MESSAGE_ID.fullmatch(parent_id)
        or fields.get("in-reply-to") != parent_id
        or item.get("id") != provider_id
        or "SENT" not in item.get("labelIds", [])
        or fields.get("message-id") != reply_id
        or fields.get("to") != req.recipient
        or "cc" in fields
        or "bcc" in fields
    ):
        raise MailError("gmail.sent_mismatch")
    return provider_id


def deliver(
    store: ArtifactStore, gmail: Gmail, address: str, run: UUID, *, verify: bool = False
) -> dict:
    box = mailbox_key(address)
    req = outbox.request(store.db, box, run)
    existing = outbox.lookup(store.db, run)
    if existing and existing["status"] == "sent" and not verify:
        return {"status": "already_sent"}
    if verify and not existing:
        raise MailError("gmail.no_reply")
    gmail.profile(box)
    if existing:
        reply_id = existing["reply_id"]
        found = _find(gmail, req, reply_id, existing["provider_id"])
        if found:
            outbox.record(store.db, run, found)
            return {"status": "verified"}
        if verify or existing["status"] != "declined":
            return {"status": existing["status"]}
    else:
        reply_id = make_msgid(domain="analyst-harness.invalid")
    content = answer(store, run, req.question)
    headers = original(gmail, req)
    raw = encode(address, req, headers, reply_id, content)
    outbox.reserve(store.db, req, reply_id)
    try:
        sent = gmail.send_reply(req.thread, raw)
    except SendDeclined:
        outbox.record(store.db, run, None)
        raise
    except Exception:
        raise MailError("gmail.send_uncertain") from None
    if sent.get("threadId") != req.thread or not sent.get("id"):
        raise MailError("gmail.send_uncertain")
    outbox.record(store.db, run, identifier(sent["id"]))
    return {"status": "sent"}
