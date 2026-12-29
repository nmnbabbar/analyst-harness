"""Only the top-level author's plain text is a request. Files are opaque inputs."""

import base64
import binascii
import re
from collections.abc import Callable

from analyst.contracts.files import Rejected, file_type, validate
from analyst.graph.state import MAX_FILES

TEXT_LIMIT = 64 * 1024
BOUNDARY = re.compile(
    r"^\s*(?:>|--\s*$|[-_]{4,}|(?:begin )?forwarded message:?|original message:?|"
    r"(?:from|sent|date|to|subject|cc):|on\s+.+wrote:\s*$|sent from my\b)",
    re.I,
)


def question(raw: bytes) -> str:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        raise Rejected("invalid_text") from None
    # Gmail sometimes wraps the reply attribution over several lines.
    text = re.split(
        r"(?im)^[ \t]*on [^\n]{1,300}(?:\n[^\n]{1,300}){0,2} wrote:[ \t\r]*$",
        text,
        maxsplit=1,
    )[0]
    lines = []
    for line in text.splitlines():
        if BOUNDARY.match(line):
            break
        lines.append(line.rstrip())
    result = "\n".join(lines).strip()
    if not 1 <= len(result) <= 2000 or "\0" in result:
        raise Rejected("invalid_question")
    return result


def _parts(payload: dict):
    stack = [(payload, 0)]
    count = 0
    while stack:
        part, depth = stack.pop()
        count += 1
        if depth > 8 or count > 64:
            raise Rejected("mime_limit")
        mime = part.get("mimeType", "").lower()
        if mime in {
            "multipart/alternative",
            "multipart/mixed",
            "multipart/related",
        } and not part.get("filename"):
            stack.extend(
                (child, depth + 1) for child in reversed(part.get("parts", []))
            )
        else:
            yield part, mime


def _size(body: dict, limit: int) -> int:
    size = body.get("size")
    if type(size) is not int or not 0 < size <= limit:
        raise Rejected("size_limit")
    return size


def _read(body: dict, fetch: Callable[[str], dict]) -> bytes:
    size = body["size"]
    if body.get("attachmentId"):
        body = fetch(body["attachmentId"])
    encoded = body.get("data", "")
    if (
        body.get("size") != size
        or not isinstance(encoded, str)
        or len(encoded) > 4 * ((size + 2) // 3)
    ):
        raise Rejected("size_mismatch")
    try:
        data = base64.b64decode(
            encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True
        )
    except (ValueError, binascii.Error):
        raise Rejected("invalid_encoding") from None
    if len(data) != size:
        raise Rejected("size_mismatch")
    return data


def extract(
    payload: dict,
    fetch: Callable[[str], dict],
    limit: int,
    *,
    allow_reply: bool = False,
) -> tuple[str, list[tuple[str, bytes]]]:
    plain = None
    files = []
    remaining = limit
    for part, mime in _parts(payload):
        name = part.get("filename", "")
        body = part.get("body", {})
        attached = any(
            h["name"].lower() == "content-disposition"
            and h["value"].strip().lower().startswith("attachment")
            for h in part.get("headers", [])
        )
        if name or attached:
            kind = file_type(name, mime)
            remaining -= _size(body, remaining)
            files.append((kind, body))
            if len(files) > MAX_FILES:
                raise Rejected("too_many_files")
        elif mime == "text/plain":
            if plain is not None:
                raise Rejected("ambiguous_text")
            _size(body, TEXT_LIMIT)
            plain = body
        elif mime != "text/html":
            raise Rejected("unsupported_part")
    if not plain:
        raise Rejected("missing_plain_text")
    if not files and not allow_reply:
        raise Rejected("missing_files")
    request = question(_read(plain, fetch))
    inputs = []
    for kind, body in files:
        data = _read(body, fetch)
        validate(kind, data)
        inputs.append((kind, data))
    return request, inputs
