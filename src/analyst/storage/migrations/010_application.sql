CREATE TABLE conversations (
    id TEXT PRIMARY KEY NOT NULL,
    channel TEXT NOT NULL CHECK(channel IN ('web','gmail')),
    owner TEXT NOT NULL,
    mailbox TEXT,
    thread TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(mailbox, owner, thread)
);
CREATE TABLE uploads (
    id TEXT PRIMARY KEY NOT NULL,
    conversation_id TEXT NOT NULL REFERENCES conversations(id),
    kind TEXT NOT NULL CHECK(kind IN ('csv','xlsx')),
    size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE jobs (
    run_id TEXT PRIMARY KEY NOT NULL REFERENCES runs(run_id),
    conversation_id TEXT NOT NULL REFERENCES conversations(id),
    state TEXT NOT NULL CHECK(state IN
        ('staged','queued','running','completed','failed','waiting','cancelled','interrupted')),
    rule_json TEXT,
    allow_code INTEGER NOT NULL DEFAULT 0,
    deliver INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    lease_until INTEGER,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX jobs_queue ON jobs(state,created_at);
CREATE TABLE messages (
    id INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES jobs(run_id),
    role TEXT NOT NULL CHECK(role IN ('request','clarification','answer')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(run_id,role)
);
CREATE TABLE events (
    id INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES jobs(run_id),
    event TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX events_by_job ON events(run_id,id);

-- Import existing mail runs without starting analysis or scheduling a reply.
INSERT INTO conversations(id,channel,owner,mailbox,thread,created_at)
SELECT min(g.run_id),'gmail',g.sender,g.mailbox,m.thread_id,min(g.created_at)
FROM gmail_intake g JOIN gmail_messages m USING(mailbox,message_id)
WHERE g.run_id IS NOT NULL GROUP BY g.mailbox,g.sender,m.thread_id;
INSERT INTO jobs(run_id,conversation_id,state,created_at)
SELECT g.run_id,c.id,CASE WHEN g.status='cancelled' THEN 'cancelled'
    WHEN g.analysis_status='running' THEN 'interrupted'
    ELSE coalesce(g.analysis_status,'staged') END,g.created_at
FROM gmail_intake g JOIN gmail_messages m USING(mailbox,message_id)
JOIN conversations c ON c.owner=g.sender AND c.mailbox=g.mailbox AND c.thread=m.thread_id
WHERE g.run_id IS NOT NULL;
INSERT INTO messages(run_id,role,content,created_at)
SELECT run_id,'request',question,created_at FROM gmail_intake WHERE run_id IS NOT NULL;

CREATE TRIGGER revoke_job AFTER UPDATE OF status ON gmail_intake
WHEN NEW.status='cancelled' AND NEW.run_id IS NOT NULL
BEGIN
    UPDATE jobs SET state='cancelled',deliver=0 WHERE run_id=NEW.run_id;
    INSERT INTO events(run_id,event) SELECT run_id,'analysis.cancelled' FROM jobs WHERE run_id=NEW.run_id;
END;
CREATE TRIGGER seal_web_inputs BEFORE INSERT ON artifacts
WHEN NEW.kind='input' AND NEW.file_type IN ('csv','xlsx')
 AND EXISTS(SELECT 1 FROM jobs WHERE run_id=NEW.run_id)
BEGIN
    SELECT RAISE(ABORT,'Submitted inputs are sealed');
END;
