"""Join checkpoint state to verified local previews for API and HTML reports."""

from sqlite3 import Connection
from uuid import UUID

from analyst.checks.records import history
from analyst.graph.state import State
from analyst.storage import attempts
from analyst.storage.artifacts import ArtifactStore, StorageError
from analyst.storage.db import connect
from analyst.tools.results import Summary


def _summary(db: Connection, run_id: str, item: dict, checks: dict) -> Summary:
    if item.get("check_id"):
        key = (item["check_id"], item["artifact_id"], item["attempt_id"])
        if key not in checks:
            raise StorageError("Missing check evidence")
        return Summary.model_validate(checks[key])

    payload = attempts.summary_json(db, run_id, item["attempt_id"], item["artifact_id"])
    return Summary.model_validate_json(payload)


def describe(store: ArtifactStore, state: State) -> dict:
    """Read previews on demand. They never go through LangGraph or Gemini."""
    result = {
        "run_id": state["run_id"],
        "status": state["status"],
        "model_calls": state["calls"],
        "repaired": state["repaired"],
        "plans": [v["plan"] for v in state["revisions"]],
        "outputs": [],
    }
    if state["status"] == "waiting":
        result["question"] = state["question"]
    if state["status"] == "failed":
        result["error"] = state["error"]
    if state.get("rule"):
        result["rule"] = state["rule"]
        result["checks"] = history(store, state["run_id"])
        store.verify(UUID(state["run_id"]), UUID(state["inputs"]["data0"]))
    checks = {
        (check["check_id"], check["approved_id"], check["attempt_id"]): check["summary"]
        for check in result.get("checks", [])
        if check["approved_id"]
    }
    with connect(store.db) as db:
        for entry in state["completed"]:
            item = entry.copy()
            store.verify(UUID(state["run_id"]), UUID(item["artifact_id"]))
            if not item["candidate"]:
                summary = _summary(db, state["run_id"], item, checks)
                item.update(preview=summary.preview, rows=summary.rows)
            result["outputs"].append(item)
    return result
