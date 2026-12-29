"""Clean only the exact Docker resources reserved by this data directory."""

import re
import subprocess
from pathlib import Path
from uuid import uuid4

from analyst.storage.db import connect

LABEL = "analyst-harness.reservation"


def reserve(path: Path | None, run: str | None) -> str:
    token = uuid4().hex
    if path and run:
        with connect(path) as db:
            db.execute(
                "INSERT INTO sandbox_containers(token,run_id) VALUES(?,?)", (token, run)
            )
    return token


def release(path: Path | None, token: str):
    if path:
        with connect(path) as db:
            db.execute("DELETE FROM sandbox_containers WHERE token=?", (token,))


def docker(*args: str) -> str:
    return subprocess.run(
        ["docker", *args],
        check=True,
        timeout=20,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    ).stdout.strip()


def cleanup(path: Path, *, mailbox: str | None = None):
    # A claim lives longer than an entire graph invocation. Allow cancelled
    # jobs the same grace period for normal container shutdown.
    with connect(path) as db:
        rows = db.execute(
            """SELECT token FROM sandbox_containers c JOIN jobs j USING(run_id)
            JOIN conversations owner ON owner.id=j.conversation_id
            WHERE owner.channel=? AND owner.mailbox IS ? AND ((j.state='running' AND j.lease_until<=unixepoch())
               OR (j.state!='running' AND (j.state!='cancelled' OR c.created_at<unixepoch()-300))
            ) LIMIT 20""",
            ("web" if mailbox is None else "gmail", mailbox),
        ).fetchall()
    for (token,) in rows:
        if not re.fullmatch("[0-9a-f]{32}", token):
            continue
        # Use the inspected immutable ID for removal, never a name prefix.
        found = docker(
            "ps",
            "-a",
            "--no-trunc",
            "--filter",
            f"label={LABEL}={token}",
            "--format",
            "{{.ID}} {{.Names}}",
        )
        if found:
            match = re.fullmatch(r"([0-9a-f]{64}) analyst-" + token, found)
            if not match:
                continue
            docker("rm", "--force", match[1])
        release(path, token)
