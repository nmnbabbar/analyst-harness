CREATE TABLE attempts (
    attempt_id TEXT PRIMARY KEY NOT NULL,
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    code_id TEXT NOT NULL REFERENCES artifacts(artifact_id),
    input_ids TEXT NOT NULL,
    started_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('running','failed','succeeded')),
    duration_ms INTEGER,
    candidate_id TEXT REFERENCES artifacts(artifact_id),
    error_code TEXT
);
CREATE INDEX attempts_by_run ON attempts(run_id,started_at);
