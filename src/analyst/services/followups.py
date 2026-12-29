"""Conversation-scoped snapshots and bounded request history."""

from sqlite3 import Connection, Row
from uuid import UUID

from analyst.storage.artifacts import ArtifactStore, StorageError
from analyst.storage.db import connect

MAX_HISTORY = 4


class Missing(Exception):
    pass


class Conflict(Exception):
    pass


def parent(db: Connection, cid: str, run: str) -> Row:
    row = db.execute(
        """SELECT state,input_version,parent_run_id FROM jobs WHERE conversation_id=? AND run_id=? AND revoked=0""",
        (cid, run),
    ).fetchone()
    if not row:
        raise Missing
    if row["state"] != "completed":
        raise Conflict
    return row


def selected(db: Connection, run: str) -> list[Row]:
    return db.execute(
        """SELECT a.artifact_id,a.file_type,a.size_bytes FROM artifacts a
        JOIN version_inputs v USING(artifact_id) JOIN jobs j USING(run_id)
        WHERE j.run_id=? AND v.version=j.input_version AND j.revoked=0
          AND a.kind='input' AND a.file_type IN ('csv','xlsx')
        ORDER BY a.rowid""",
        (run,),
    ).fetchall()


def snapshots(store: ArtifactStore, cid: str, run: str) -> list[tuple[str, bytes]]:
    """Re-read only the selected original inputs. Never reuse a derived output."""
    with connect(store.db) as db:
        parent(db, cid, run)
        rows = selected(db, run)
    if not rows or sum(row["size_bytes"] for row in rows) > store.max_bytes:
        raise StorageError("Prior inputs unavailable or too large")
    return [
        (row["file_type"], store.read(UUID(run), UUID(row["artifact_id"]))[1])
        for row in rows
    ]


def bind(
    db: Connection,
    cid: str,
    run: str,
    prior: str | None,
    *,
    reuse: bool,
    alternative_count: int,
):
    """A replacement is a complete ordered set. Both options stay sealed while waiting."""
    previous = parent(db, cid, prior)["input_version"] if prior else None
    version = (
        previous
        if reuse
        else db.execute(
            """SELECT coalesce(max(v.version),0)+1
        FROM version_inputs v JOIN artifacts a USING(artifact_id) JOIN jobs j USING(run_id)
        WHERE j.conversation_id=?""",
            (cid,),
        ).fetchone()[0]
    )
    files = db.execute(
        """SELECT artifact_id FROM artifacts WHERE run_id=? AND kind='input'
                    AND file_type IN ('csv','xlsx') ORDER BY rowid""",
        (run,),
    ).fetchall()
    split = len(files) - alternative_count
    db.executemany(
        "INSERT INTO version_inputs VALUES(?,?)",
        [(row[0], version if i < split else previous) for i, row in enumerate(files)],
    )
    db.execute(
        "UPDATE jobs SET input_version=?,parent_run_id=? WHERE run_id=?",
        (None if alternative_count else version, prior, run),
    )
    if alternative_count:
        prompt = f"Which files should I use? Reply 'previous' for version {previous} or 'new' for version {version}."
        db.execute(
            "INSERT INTO messages(run_id,role,content) VALUES(?,'version_question',?)",
            (run, prompt),
        )


def choose(db: Connection, run: str, text: str):
    options = db.execute(
        """SELECT DISTINCT v.version FROM version_inputs v JOIN artifacts a USING(artifact_id)
                          WHERE a.run_id=? ORDER BY v.version""",
        (run,),
    ).fetchall()
    if len(options) != 2:
        raise Conflict
    old, new = [row[0] for row in options]
    choices = {
        "previous": old,
        "new": new,
        f"version {old}": old,
        f"version {new}": new,
    }
    value = choices.get(text.strip().lower().rstrip(".!"))
    if value is None:
        raise StorageError("Reply with previous or new")
    db.execute("UPDATE jobs SET input_version=? WHERE run_id=?", (value, run))


def memory(db: Connection, cid: str, prior: str | None) -> list[dict]:
    """At most four earlier requests on this branch. No IDs, rows, plans or scripts."""
    turns = []
    while prior and len(turns) < MAX_HISTORY:
        previous = parent(db, cid, prior)
        turn = dict(
            db.execute(
                """SELECT role,content FROM messages WHERE run_id=?
                     AND role IN ('request','clarification','answer')""",
                (prior,),
            )
        )
        turns.append(turn)
        prior = previous["parent_run_id"]
    return turns[::-1]
