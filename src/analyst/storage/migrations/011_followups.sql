ALTER TABLE jobs ADD COLUMN parent_run_id TEXT REFERENCES jobs(run_id);
ALTER TABLE jobs ADD COLUMN input_version INTEGER;
ALTER TABLE jobs ADD COLUMN revoked INTEGER NOT NULL DEFAULT 0;
CREATE INDEX jobs_conversation ON jobs(conversation_id, input_version);

-- Number existing snapshot sets in submission order. No work is scheduled.
WITH numbered AS (
    SELECT run_id, row_number() OVER (PARTITION BY conversation_id ORDER BY rowid) AS version
    FROM jobs
)
UPDATE jobs SET input_version=(SELECT version FROM numbered WHERE numbered.run_id=jobs.run_id);

CREATE TABLE version_inputs (
    artifact_id TEXT PRIMARY KEY REFERENCES artifacts(artifact_id),
    version INTEGER NOT NULL CHECK(version > 0)
);
INSERT INTO version_inputs
SELECT a.artifact_id,j.input_version FROM artifacts a JOIN jobs j USING(run_id)
WHERE a.kind='input' AND a.file_type IN ('csv','xlsx');

-- Reapproval must not restore permission to use earlier mail.
UPDATE jobs SET revoked=1 WHERE run_id IN (
    SELECT g.run_id FROM gmail_intake g LEFT JOIN gmail_approved_senders a
    ON g.mailbox=a.mailbox AND g.sender=a.address
    WHERE g.status='cancelled' OR a.address IS NULL
);
CREATE TRIGGER expire_mail_history AFTER DELETE ON gmail_approved_senders
BEGIN
    UPDATE jobs SET revoked=1,deliver=0 WHERE conversation_id IN (
        SELECT id FROM conversations WHERE mailbox=OLD.mailbox AND owner=OLD.address
    );
END;

ALTER TABLE messages RENAME TO previous_messages;
CREATE TABLE messages (
    id INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES jobs(run_id),
    role TEXT NOT NULL CHECK(role IN ('request','clarification','answer','version_question','version_answer')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    source_message_id TEXT,
    UNIQUE(run_id,role)
);
INSERT INTO messages(id,run_id,role,content,created_at) SELECT * FROM previous_messages;
DROP TABLE previous_messages;

-- Each outbound turn has an independent reservation, including the final result.
ALTER TABLE gmail_replies RENAME TO previous_replies;
CREATE TABLE gmail_replies (
    run_id TEXT NOT NULL REFERENCES gmail_intake(run_id),
    mailbox TEXT NOT NULL,
    message_id TEXT NOT NULL,
    reply_id TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL CHECK(status IN ('uncertain','sent','declined')),
    provider_id TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sent_at TEXT,
    kind TEXT NOT NULL DEFAULT 'result' CHECK(kind IN ('version_question','clarification','result')),
    PRIMARY KEY(run_id,kind),
    UNIQUE(mailbox,message_id,kind),
    FOREIGN KEY(mailbox,message_id) REFERENCES gmail_messages(mailbox,message_id),
    CHECK ((status='sent') = (provider_id IS NOT NULL))
);
INSERT INTO gmail_replies SELECT *, 'result' FROM previous_replies;
DROP TABLE previous_replies;
