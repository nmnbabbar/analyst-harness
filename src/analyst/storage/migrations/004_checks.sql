-- One independent decision per calculation attempt. Preserve the original candidate.
CREATE TABLE checks (
    check_id TEXT PRIMARY KEY NOT NULL,
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    attempt_id TEXT NOT NULL UNIQUE REFERENCES attempts(attempt_id),
    source_id TEXT NOT NULL REFERENCES artifacts(artifact_id),
    candidate_id TEXT NOT NULL REFERENCES artifacts(artifact_id),
    approved_id TEXT UNIQUE REFERENCES artifacts(artifact_id),
    rule_json TEXT NOT NULL,
    version INTEGER NOT NULL,
    verdict TEXT NOT NULL CHECK(verdict IN ('pass','reject','inconclusive')),
    reason TEXT,
    evidence_json TEXT,
    created_at TEXT NOT NULL,
    CHECK ((verdict='pass') = (approved_id IS NOT NULL)),
    CHECK ((verdict='pass') = (evidence_json IS NOT NULL))
);
CREATE INDEX checks_by_run ON checks(run_id,created_at);
