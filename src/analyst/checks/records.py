"""Persist a check in the same transaction as its approved artifact."""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from sqlite3 import Connection
from uuid import UUID, uuid4

from analyst.checks.evidence import Evidence
from analyst.checks.policy import RETRYABLE, Rule
from analyst.contracts.execution import ExecutionRequest
from analyst.storage.artifacts import ArtifactStore
from analyst.storage.db import connect


@dataclass(frozen=True)
class CheckRecord:
    request: ExecutionRequest
    candidate: UUID
    rule: Rule
    reason: str | None
    evidence: Evidence | None
    check_id: str = field(default_factory=lambda: str(uuid4()))

    def save(self, db: Connection, approved: str | None = None) -> None:
        verdict = (
            "pass"
            if approved
            else ("reject" if self.reason in RETRYABLE else "inconclusive")
        )
        db.execute(
            """INSERT INTO checks(check_id,run_id,attempt_id,source_id,candidate_id,approved_id,
                       rule_json,version,verdict,reason,evidence_json,created_at)
                       VALUES(?,?,?,?,?,?,?,1,?,?,?,?)""",
            (
                self.check_id,
                str(self.request.run_id),
                str(self.request.attempt_id),
                str(self.request.input_ids[0]),
                str(self.candidate),
                approved,
                self.rule.model_dump_json(),
                verdict,
                self.reason,
                self.evidence.model_dump_json() if self.evidence else None,
                datetime.now(UTC).isoformat(),
            ),
        )


def history(store: ArtifactStore, run_id: str):
    with connect(store.db) as db:
        rows = db.execute(
            "SELECT * FROM checks WHERE run_id=? ORDER BY created_at", (run_id,)
        ).fetchall()
    results = []
    for row in rows:
        item = dict(row)
        item["rule"] = json.loads(item.pop("rule_json"))
        details = item.pop("evidence_json")
        if details:
            evidence = Evidence.model_validate_json(details)
            item["facts"] = evidence.facts.model_dump()
            item["summary"] = evidence.summary.model_dump()
        results.append(item)
    return results
