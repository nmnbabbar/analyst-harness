"""Read the conversation history available to the single local operator."""

from pathlib import Path
from sqlite3 import Connection
from uuid import UUID

from analyst.services import requests
from analyst.storage.db import connect

PAGE_SIZE = 20


def conversations(path: Path):
    with connect(path) as db:
        return [
            dict(r)
            for r in db.execute(
                "SELECT id,channel,created_at FROM conversations ORDER BY rowid DESC"
            )
        ]


def search(
    path: Path, *, text: str = "", channel: str | None = None, before: int | None = None
):
    """Seek by last message ID so new chats cannot shift older pages."""
    with connect(path) as db:
        db.create_function("casefold", 1, str.casefold)
        rows = db.execute(
            """
            WITH activity AS (
                SELECT c.id, c.channel, min(m.id) FILTER (WHERE m.role='request') AS first_request,
                       max(m.id) AS latest,
                       max(m.id) FILTER (WHERE :text='' OR instr(casefold(m.content),:text)>0) AS hit
                FROM conversations c JOIN jobs j ON j.conversation_id=c.id
                JOIN messages m USING(run_id)
                WHERE (:channel IS NULL OR c.channel=:channel)
                GROUP BY c.id
                HAVING hit IS NOT NULL AND (:before IS NULL OR latest < :before)
            )
            SELECT a.id, a.channel, a.latest, substr(first.content,1,100) AS title,
                   last.created_at AS updated_at, a.hit AS match_id, matched.content AS snippet
            FROM activity a JOIN messages first ON first.id=a.first_request
            JOIN messages last ON last.id=a.latest JOIN messages matched ON matched.id=a.hit
            ORDER BY a.latest DESC LIMIT :size
        """,
            {
                "text": text.casefold(),
                "channel": channel,
                "before": before,
                "size": PAGE_SIZE + 1,
            },
        ).fetchall()
    items = []
    for row in rows[:PAGE_SIZE]:
        item = dict(row)
        item.pop("latest")
        content = item["snippet"]
        start = max(0, content.casefold().find(text.casefold()) - 30)
        item["snippet"] = (
            ("…" if start else "") + content[start : start + 120] if text else ""
        )
        items.append(item)
    cursor = rows[PAGE_SIZE - 1]["latest"] if len(rows) > PAGE_SIZE else None
    return {"items": items, "before": cursor}


def _versions(db: Connection, cid: UUID):
    """Keep one ordered file set per version, including pending Gmail choices."""
    versions = {}
    for row in db.execute(
        """
        SELECT v.version, j.run_id, j.created_at, a.file_type, a.size_bytes
        FROM jobs j JOIN artifacts a USING(run_id) JOIN version_inputs v USING(artifact_id)
        WHERE j.conversation_id=? AND j.revoked=0
        ORDER BY v.version, j.rowid, a.rowid
    """,
        (str(cid),),
    ):
        version, run, created, kind, size = row
        if version not in versions:
            versions[version] = dict(
                version=version, run_id=run, created_at=created, files=[]
            )
        if versions[version]["run_id"] == run:
            versions[version]["files"].append(dict(kind=kind, size_bytes=size))
    return list(versions.values())


def conversation(path: Path, cid: UUID):
    with connect(path) as db:
        db.execute("BEGIN")
        row = db.execute(
            "SELECT id,channel,created_at FROM conversations WHERE id=?", (str(cid),)
        ).fetchone()
        if not row:
            raise requests.Missing
        messages = db.execute(
            """SELECT m.id,m.run_id,m.role,m.content,m.created_at,j.state,j.input_version,j.parent_run_id
                        FROM messages m JOIN jobs j USING(run_id)
                        WHERE j.conversation_id=? ORDER BY m.id""",
            (str(cid),),
        )
        return {
            **dict(row),
            "messages": [dict(r) for r in messages],
            "versions": _versions(db, cid),
        }


def attachments(path: Path, cid: UUID):
    with connect(path) as db:
        row = db.execute(
            "SELECT channel FROM conversations WHERE id=?", (str(cid),)
        ).fetchone()
        if not row:
            raise requests.Missing
        if row["channel"] == "web":
            records = db.execute(
                "SELECT id,kind,size_bytes,created_at FROM uploads WHERE conversation_id=? ORDER BY rowid",
                (str(cid),),
            )
        else:
            records = db.execute(
                """SELECT a.artifact_id AS id,file_type AS kind,size_bytes,a.created_at,a.run_id,v.version AS input_version
                 FROM artifacts a JOIN jobs j USING(run_id) JOIN version_inputs v USING(artifact_id) WHERE j.conversation_id=?
                 AND a.kind='input' AND file_type IN ('xlsx','csv') ORDER BY a.rowid""",
                (str(cid),),
            )
        return [dict(r) for r in records]


def analyses(path: Path):
    with connect(path) as db:
        return [
            dict(row)
            for row in db.execute("""SELECT r.run_id,j.conversation_id,j.input_version,j.parent_run_id,
                coalesce(j.state,r.status) AS status,r.created_at FROM runs r
                LEFT JOIN jobs j USING(run_id) ORDER BY r.rowid DESC""")
        ]
