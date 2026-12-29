"""Local operator credentials and time-limited, workspace-only grants."""

import hmac
import os
import secrets
import time
from pathlib import Path

from analyst.config import Settings

SESSION_SECONDS = 7 * 24 * 3600


def operator_token(settings: Settings) -> str:
    if settings.api_token:
        return settings.api_token.get_secret_value()
    root = (
        Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
        / "AnalystHarness"
    )
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = root / "api-token"
    if not path.exists():
        with open(
            path,
            "x",
            encoding="ascii",
            opener=lambda p, flags: os.open(p, flags, 0o600),
        ) as stream:
            stream.write(secrets.token_urlsafe(32))
    token = path.read_text(encoding="ascii").strip()
    if len(token) < 24:
        raise RuntimeError("Invalid local API token")
    return token


def workspace_grant(token: str, lifetime: int = SESSION_SECONDS) -> str:
    payload = f"workspace.{int(time.time()) + lifetime}.{secrets.token_hex(16)}"
    signature = hmac.digest(token.encode(), payload.encode(), "sha256").hex()
    return f"{payload}.{signature}"


def valid_grant(token: str, grant: str) -> bool:
    payload, _, signature = grant.rpartition(".")
    parts = payload.split(".")
    if (
        len(parts) != 3
        or parts[0] != "workspace"
        or not parts[1].isascii()
        or not parts[1].isdecimal()
        or len(parts[1]) > 12
    ):
        return False
    expected = hmac.digest(token.encode(), payload.encode(), "sha256").hex()
    return (
        secrets.compare_digest(expected.encode(), signature.encode())
        and int(parts[1]) > time.time()
    )
