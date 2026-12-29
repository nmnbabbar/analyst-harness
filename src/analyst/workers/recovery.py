"""Reconcile expired work without replaying unknown external effects."""

from pathlib import Path
from sqlite3 import Connection

from langgraph.checkpoint.sqlite import SqliteSaver

from analyst.graph.build import build
from analyst.graph.state import remaining
from analyst.services.requests import event
from analyst.storage.db import connect
from analyst.tools.registry import lookup


def checkpoint(path: Path, run: str):
    file = path.with_name("checkpoints.sqlite")
    if not file.is_file():
        return None
    with SqliteSaver.from_conn_string(str(file)) as saver:
        graph = build(None, None, saver)
        return graph.get_state({"configurable": {"thread_id": run}})


def can_continue(db: Connection, run: str, snapshot, *, legacy: bool) -> bool:
    if not snapshot or snapshot.values.get("run_id") != run:
        return False
    state = snapshot.values
    if any(task.error for task in snapshot.tasks):
        return False
    if not snapshot.next:
        return state["status"] in {"completed", "failed"}
    # Before a provider call we may continue. After dispatch only a newer
    # checkpoint can prove the result was recorded.
    node = snapshot.next[0]
    if node == "plan" or (
        node == "prepare" and lookup(remaining(state)[0]["tool"]).backend != "recipe"
    ):
        return (
            not legacy
            and not db.execute(
                "SELECT 1 FROM model_calls WHERE run_id=? AND call_number=?",
                (run, state["calls"]),
            ).fetchone()
        )
    return node in {
        "inspect",
        "reserve_plan",
        "reserve_code",
        "prepare",
        "execute",
        "check",
        "clarify",
    }


def reconcile(db: Connection, path: Path, row):
    run = row["run_id"]
    state = row["status"]
    resume = False
    error = None
    unfinished = db.execute(
        """UPDATE attempts SET status='failed',error_code='interrupted'
        WHERE run_id=? AND status='running'""",
        (run,),
    ).rowcount
    if state in {"pending", "running"}:
        state = "interrupted"
        if not unfinished:
            try:
                snapshot = checkpoint(path, run)
                if can_continue(
                    db, run, snapshot, legacy=row["error"] == "legacy_execution"
                ):
                    state = "queued"
                    resume = True
                elif (
                    row["status"] == "pending"
                    and not db.execute(
                        "SELECT 1 FROM events WHERE run_id=? AND event LIKE '%.started' AND event!='analysis.started'",
                        (run,),
                    ).fetchone()
                    and not (snapshot and snapshot.values)
                ):
                    state = "queued"
            except Exception:
                # An unreadable checkpoint must not prevent other jobs recovering.
                error = "invalid_checkpoint"
        if state == "interrupted":
            error = error or (
                "unfinished_attempt" if unfinished else "recovery_needs_review"
            )
            db.execute("UPDATE runs SET status='failed' WHERE run_id=?", (run,))
            db.execute(
                "UPDATE gmail_intake SET analysis_status='failed' WHERE run_id=?",
                (run,),
            )
        else:
            db.execute("UPDATE runs SET status='pending' WHERE run_id=?", (run,))
            db.execute(
                """UPDATE gmail_intake SET analysis_status=CASE WHEN EXISTS(
                SELECT 1 FROM messages WHERE run_id=? AND role='answer') THEN 'waiting' END
                WHERE run_id=?""",
                (run, run),
            )
    db.execute(
        """UPDATE jobs SET state=?,lease_until=NULL,resume_checkpoint=?,error=?,
               deliver=CASE WHEN ? IN ('queued','completed') THEN deliver ELSE 0 END
               WHERE run_id=?""",
        (state, resume, error, state, run),
    )
    event(db, run, "recovery." + ("checkpoint" if resume else state))
    event(db, run, "analysis." + state)


def recover(path: Path, *, mailbox: str | None = None):
    owner = ("web" if mailbox is None else "gmail", mailbox)
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        expired = db.execute(
            """SELECT j.run_id,j.error,r.status FROM jobs j JOIN runs r USING(run_id)
            JOIN conversations c ON c.id=j.conversation_id
            WHERE c.channel=? AND c.mailbox IS ? AND
            ((j.state='running' AND j.lease_until<=unixepoch())
               OR (j.state='interrupted' AND j.error='legacy_execution'))""",
            owner,
        ).fetchall()
        for row in expired:
            reconcile(db, path, row)
        db.execute(
            """UPDATE attempts SET status='failed',error_code='interrupted'
            WHERE status='running' AND run_id IN
            (SELECT j.run_id FROM jobs j JOIN conversations c ON c.id=j.conversation_id
             WHERE c.channel=? AND c.mailbox IS ? AND j.state IN ('cancelled','interrupted','failed'))""",
            owner,
        )
