CREATE TABLE gmail_approved_senders (
    mailbox TEXT NOT NULL,
    address TEXT NOT NULL,
    approved_ms INTEGER NOT NULL,
    PRIMARY KEY (mailbox, address)
);

-- Only this table feeds request intake. Revocation also cancels pending entries.
CREATE TABLE gmail_pending_requests (
    mailbox TEXT NOT NULL,
    message_id TEXT NOT NULL,
    sender TEXT NOT NULL,
    PRIMARY KEY (mailbox, message_id),
    FOREIGN KEY (mailbox, message_id) REFERENCES gmail_messages(mailbox, message_id),
    FOREIGN KEY (mailbox, sender) REFERENCES gmail_approved_senders(mailbox, address)
        ON DELETE CASCADE
);
