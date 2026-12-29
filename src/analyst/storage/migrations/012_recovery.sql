ALTER TABLE jobs ADD COLUMN resume_checkpoint INTEGER NOT NULL DEFAULT 0;
ALTER TABLE jobs ADD COLUMN delivery_lease INTEGER;
ALTER TABLE gmail_replies ADD COLUMN verify_after INTEGER NOT NULL DEFAULT 0;
CREATE INDEX pending_verification ON gmail_replies(mailbox,status,verify_after);

-- Persist the boundary before crossing into a paid provider.
CREATE TABLE model_calls (
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    call_number INTEGER NOT NULL,
    PRIMARY KEY(run_id,call_number)
);
-- A random token is both a durable reservation and a Docker ownership label.
CREATE TABLE sandbox_containers (
    token TEXT PRIMARY KEY NOT NULL,
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    created_at INTEGER NOT NULL DEFAULT (unixepoch())
);
CREATE INDEX containers_by_run ON sandbox_containers(run_id);

-- Older runs had no durable provider dispatch record. Reconcile their local
-- work but never assume a pending model call is safe to repeat.
UPDATE jobs SET error='legacy_execution'
WHERE state IN ('running','interrupted') AND revoked=0;
