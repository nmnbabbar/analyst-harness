CREATE TABLE gmail_sync (
    mailbox TEXT PRIMARY KEY NOT NULL,
    history_id TEXT NOT NULL,
    started_ms INTEGER NOT NULL
);

CREATE TABLE gmail_messages (
    mailbox TEXT NOT NULL REFERENCES gmail_sync(mailbox),
    message_id TEXT NOT NULL,
    thread_id TEXT NOT NULL,
    discovered_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (mailbox, message_id)
);
