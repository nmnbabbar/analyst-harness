"""Google Desktop OAuth. Never put tokens in the project or the run database."""

import json
from pathlib import Path

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from keyring.backends.Windows import WinVaultKeyring

SCOPE = "https://www.googleapis.com/auth/gmail.metadata"
READ = "https://www.googleapis.com/auth/gmail.readonly"
SEND = "https://www.googleapis.com/auth/gmail.send"
TOKEN_URL = "https://oauth2.googleapis.com/token"


class MailError(Exception):
    """Only fixed event names can be shown to the operator."""


def mailbox_key(address: str) -> str:
    local, _, domain = address.strip().lower().partition("@")
    if not local or not domain or "@" in domain:
        raise MailError("gmail.invalid_mailbox")
    if domain == "gmail.com":
        local = local.replace(".", "")
    return f"{local}@{domain}"


def authorize(
    path: Path, mailbox: str, *, read: bool = False, send: bool = False
) -> Credentials:
    scopes = [READ, SEND] if send else [READ] if read else [SCOPE]
    try:
        installed = json.loads(path.read_text(encoding="utf-8-sig"))["installed"]
        client = {
            "client_id": installed["client_id"],
            "client_secret": installed["client_secret"],
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": TOKEN_URL,
        }
    except (OSError, ValueError, TypeError, KeyError):
        raise MailError("gmail.desktop_client_required") from None
    flow = InstalledAppFlow.from_client_config(
        {"installed": client}, scopes=scopes, autogenerate_code_verifier=True
    )
    credentials = flow.run_local_server(
        host="127.0.0.1",
        port=0,
        timeout_seconds=180,
        authorization_prompt_message=None,
        success_message="Return to AnalystHarness to check the account connection.",
        prompt="consent",
        login_hint=mailbox,
    )
    if not credentials.refresh_token or set(credentials.granted_scopes or ()) != set(
        scopes
    ):
        raise MailError("gmail.scope_mismatch")
    return credentials


def vault() -> WinVaultKeyring:
    backend = WinVaultKeyring()
    backend.persist = "local machine"
    return backend


def save(mailbox: str, credentials: Credentials) -> None:
    # Exclude the short-lived access token. The next process refreshes it.
    data = {
        "client_id": credentials.client_id,
        "client_secret": credentials.client_secret,
        "refresh_token": credentials.refresh_token,
        "scopes": list(credentials.granted_scopes),
    }
    vault().set_password(f"AnalystHarness.Gmail.{mailbox}", mailbox, json.dumps(data))


def load(mailbox: str) -> Credentials:
    value = vault().get_password(f"AnalystHarness.Gmail.{mailbox}", mailbox)
    if not value:
        raise MailError("gmail.auth_required")
    data = json.loads(value)
    scopes = data.get("scopes", [data.get("scope", SCOPE)])
    if set(scopes) not in ({SCOPE}, {READ}, {READ, SEND}):
        raise MailError("gmail.scope_mismatch")
    return Credentials(
        None,
        refresh_token=data["refresh_token"],
        client_id=data["client_id"],
        client_secret=data["client_secret"],
        token_uri=TOKEN_URL,
        scopes=scopes,
    )
