"""Wire format shared by built-in recipes and independent checks."""

import json

MAX_OUTPUT_BYTES = 16 * 1024 * 1024
MAX_HEADER_BYTES = 32 * 1024
HEADER_ALLOWANCE = MAX_HEADER_BYTES + 1  # Include the newline separator.


def split_reply(payload: bytes) -> tuple[dict, bytes]:
    header, separator, data = payload.partition(b"\n")
    if not separator or len(header) > MAX_HEADER_BYTES:
        raise ValueError("Invalid result header")
    fields = json.loads(header)
    if not isinstance(fields, dict):
        raise ValueError("Expected a result object")
    return fields, data
