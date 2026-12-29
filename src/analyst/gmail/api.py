"""Fixed Gmail endpoints for polling, intake and private replies."""

import re
from collections.abc import Iterator

import requests
from google.auth.transport.requests import AuthorizedSession

from analyst.gmail.auth import MailError, mailbox_key

BASE = "https://gmail.googleapis.com/gmail/v1/users/me/"


class TemporaryFailure(MailError):
    pass


class SendDeclined(MailError):
    """The API explicitly refused the request."""


def identifier(value: str) -> str:
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", value):
        raise MailError("gmail.invalid_response")
    return value


def inbox(item: dict) -> bool:
    labels = item.get("labelIds", [])
    return "INBOX" in labels and not {"SENT", "DRAFT", "SPAM", "TRASH"}.intersection(
        labels
    )


class Gmail:
    def __init__(self, session: AuthorizedSession):
        self.session = session

    def _get(self, path: str, **params: str | list[str]) -> dict:
        try:
            response = self.session.get(
                BASE + path, params=params, timeout=20, allow_redirects=False
            )
        except (requests.Timeout, requests.ConnectionError):
            raise TemporaryFailure("gmail.unavailable") from None
        status = response.status_code
        if status == 404 and path != "profile":
            raise FileNotFoundError
        if status == 429 or status >= 500:
            raise TemporaryFailure("gmail.retry_later")
        if status != 200:
            raise MailError(
                "gmail.access_denied"
                if status in {401, 403}
                else "gmail.request_failed"
            )
        return response.json()

    def profile(self, mailbox: str) -> str:
        data = self._get("profile", fields="emailAddress,historyId")
        if mailbox_key(data["emailAddress"]) != mailbox:
            raise MailError("gmail.wrong_account")
        return identifier(data["historyId"])

    def _pages(self, path: str, **params: str) -> Iterator[dict]:
        while True:
            page = self._get(path, **params)
            yield page
            token = page.get("nextPageToken")
            if not token:
                return
            if token == params.get("pageToken"):
                raise MailError("gmail.invalid_response")
            params["pageToken"] = token

    def changes(self, cursor: str) -> tuple[str, dict[str, str]]:
        messages = {}
        for page in self._pages(
            "history",
            startHistoryId=cursor,
            historyTypes="messageAdded",
            fields="nextPageToken,historyId,history(messagesAdded(message(id,threadId,labelIds)))",
        ):
            for event in page.get("history", []):
                for addition in event.get("messagesAdded", []):
                    item = addition["message"]
                    if "labelIds" not in item:
                        item = self._metadata(item["id"])
                    if item and inbox(item):
                        messages[identifier(item["id"])] = identifier(item["threadId"])
        return identifier(page["historyId"]), messages

    def _metadata(self, message_id: str) -> dict | None:
        try:
            return self._get(
                "messages/" + identifier(message_id),
                format="metadata",
                fields="id,threadId,labelIds,internalDate",
            )
        except FileNotFoundError:
            return None  # Deleted between listing and inspection.

    def sender_metadata(self, mid: str) -> dict | None:
        try:
            item = self._get(
                "messages/" + identifier(mid),
                format="metadata",
                metadataHeaders=[
                    "From",
                    "Return-Path",
                    "Authentication-Results",
                    "Auto-Submitted",
                    "List-Id",
                    "Precedence",
                ],
                fields="id,labelIds,internalDate,sizeEstimate,payload(headers)",
            )
        except FileNotFoundError:
            return None
        return item if item.get("id") == mid and inbox(item) else None

    def content(self, mid: str) -> dict:
        return self._get(
            "messages/" + identifier(mid),
            format="full",
            fields="id,threadId,labelIds,payload",
        )

    def headers(self, mid: str, names: list[str]) -> dict:
        return self._get(
            "messages/" + identifier(mid),
            format="metadata",
            metadataHeaders=names,
            fields="id,threadId,labelIds,payload(headers)",
        )

    def sent_matches(self, thread: str, reply_id: str) -> list[dict]:
        # Gmail may replace the RFC Message-ID. Look only in the original thread.
        data = self._get(
            "threads/" + identifier(thread),
            format="metadata",
            metadataHeaders=["X-Analyst-Reply-ID", "Message-ID"],
            fields="messages(id,threadId,labelIds,payload(headers))",
        )
        return [
            m
            for m in data.get("messages", [])
            if "SENT" in m.get("labelIds", [])
            and any(
                h["name"].lower() in {"x-analyst-reply-id", "message-id"}
                and h["value"].strip() == reply_id
                for h in m.get("payload", {}).get("headers", [])
            )
        ]

    def send_reply(self, thread: str, raw: str) -> dict:
        # Never retry a POST on uncertain transport or server errors.
        response = self.session.post(
            BASE + "messages/send",
            json={"threadId": identifier(thread), "raw": raw},
            allow_redirects=False,
            timeout=30,
        )
        if response.status_code in {400, 401, 403, 404, 413, 429}:
            raise SendDeclined("gmail.send_declined")
        if response.status_code != 200:
            raise MailError("gmail.send_uncertain")
        return response.json()

    def attachment(self, mid: str, aid: str) -> dict:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,4096}", aid):
            raise MailError("gmail.invalid_response")
        return self._get(
            "messages/" + identifier(mid) + "/attachments/" + aid, fields="size,data"
        )

    def recover(self, started_ms: int) -> dict[str, str]:
        # Expired history requires a full inbox scan. Never import pre-start mail.
        messages = {}
        for page in self._pages(
            "messages", labelIds="INBOX", fields="nextPageToken,messages(id)"
        ):
            for entry in page.get("messages", []):
                item = self._metadata(entry["id"])
                if item is None or int(item["internalDate"]) < started_ms:
                    continue
                if inbox(item):
                    messages[identifier(item["id"])] = identifier(item["threadId"])
        return messages
