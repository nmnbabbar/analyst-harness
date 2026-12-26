-- A committed reservation is the point of no automatic resend.
CREATE TABLE gmail_replies (
    run_id TEXT PRIMARY KEY NOT NULL REFERENCES gmail_intake(run_id),
    mailbox TEXT NOT NULL,
    message_id TEXT NOT NULL,
    reply_id TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL CHECK (status IN ('uncertain','sent','declined')),
    provider_id TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sent_at TEXT,
    UNIQUE(mailbox,message_id),
    FOREIGN KEY (mailbox,message_id) REFERENCES gmail_messages(mailbox,message_id),
    CHECK ((status='sent') = (provider_id IS NOT NULL))
);
