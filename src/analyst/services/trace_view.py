"""Read the operator's run history without resuming a graph or a mailbox."""

import json
from difflib import unified_diff
from uuid import UUID

from analyst.sandbox.docker import IMAGE
from analyst.sandbox.service import MAX_SCRIPT_BYTES
from analyst.services.followups import Missing, selected
from analyst.storage.artifacts import ArtifactStore
from analyst.storage.db import connect
from analyst.workers.recovery import checkpoint


def overview(store: ArtifactStore, run: UUID) -> dict:
    key = str(run)
    with connect(store.db) as db:
        db.execute("BEGIN")
        job = db.execute(
            """SELECT j.conversation_id, j.state, j.input_version, j.allow_code, c.channel,
                      j.deliver, j.rule_json
               FROM jobs j JOIN conversations c ON c.id=j.conversation_id
               WHERE run_id=? AND revoked=0""",
            (key,),
        ).fetchone()
        if not job:
            raise Missing
        messages = dict(
            db.execute(
                "SELECT role,content FROM messages WHERE run_id=? ORDER BY id", (key,)
            )
        )
        files = [dict(row) for row in selected(db, key)]
        attempts = []
        for row in db.execute(
            """SELECT a.attempt_id,a.status,a.duration_ms,a.error_code,a.input_ids,
                      a.candidate_id,b.file_type,c.verdict,c.reason,c.approved_id,c.version
               FROM attempts a JOIN artifacts b ON b.artifact_id=a.code_id AND b.run_id=a.run_id
               LEFT JOIN checks c ON c.attempt_id=a.attempt_id AND c.run_id=a.run_id
               WHERE a.run_id=? ORDER BY a.rowid""",
            (key,),
        ):
            item = dict(row)
            item["input_ids"] = json.loads(item["input_ids"])
            attempts.append(item)
        replies = [
            dict(row)
            for row in db.execute(
                "SELECT kind,status FROM gmail_replies WHERE run_id=? ORDER BY rowid",
                (key,),
            )
        ]
    # Return only the fields required for inspection, never the checkpoint itself.
    snapshot = checkpoint(store.db, key)
    state = snapshot.values if snapshot and snapshot.values.get("run_id") == key else {}
    for index, file in enumerate(files):
        alias = f"data{index}"
        file["alias"] = alias
        if state.get("inputs", {}).get(alias) == file["artifact_id"]:
            file["sheets"] = state.get("profiles", {}).get(alias, {}).get("sheets", [])
    data = dict(job)
    rule = data.pop("rule_json")
    return dict(
        **data,
        messages=messages,
        files=files,
        attempts=attempts,
        rule=json.loads(rule) if rule else None,
        replies=replies,
        plans=[rev["plan"] for rev in state.get("revisions", [])],
        validation_errors=state.get("validation_errors", []),
        repaired=bool(state.get("repaired")),
        image=IMAGE,
    )


def source(store: ArtifactStore, run: UUID, attempt: UUID) -> dict:
    # Never accept an artifact ID or a path from the browser.
    with connect(store.db) as db:
        rows = db.execute(
            """SELECT a.attempt_id,a.code_id,b.file_type,a.input_ids,a.status,c.verdict
               FROM attempts a JOIN jobs j ON j.run_id=a.run_id
               JOIN artifacts b ON b.artifact_id=a.code_id AND b.run_id=a.run_id
               LEFT JOIN checks c ON c.attempt_id=a.attempt_id AND c.run_id=a.run_id
               WHERE a.run_id=? AND j.revoked=0 AND j.allow_code=1 AND b.kind='input'
                 AND b.file_type IN ('py','sql') AND b.size_bytes<=?
               ORDER BY a.rowid""",
            (str(run), MAX_SCRIPT_BYTES),
        ).fetchall()

    def read(row):
        _, raw = store.read(run, UUID(row["code_id"]))
        return raw.decode("utf-8")

    for i, row in enumerate(rows):
        if row["attempt_id"] != str(attempt):
            continue
        code = read(row)
        result = dict(language=row["file_type"], source=code)
        if i:
            previous = rows[i - 1]
            if (
                previous["file_type"] == row["file_type"]
                and previous["input_ids"] == row["input_ids"]
                and (previous["status"] == "failed" or previous["verdict"] == "reject")
            ):
                before = read(previous)
                result["previous_id"] = previous["attempt_id"]
                result["diff"] = list(
                    unified_diff(
                        before.splitlines(),
                        code.splitlines(),
                        fromfile="Previous script",
                        tofile="Replacement script",
                        lineterm="",
                    )
                )
        return result
    raise Missing
