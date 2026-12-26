CREATE TABLE gmail_intake (
    mailbox TEXT NOT NULL,
    message_id TEXT NOT NULL,
    sender TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ready','rejected','cancelled')),
    reason TEXT,
    question TEXT,
    run_id TEXT UNIQUE REFERENCES runs(run_id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (mailbox, message_id),
    FOREIGN KEY (mailbox, message_id) REFERENCES gmail_messages(mailbox, message_id),
    CHECK ((status='rejected' AND reason IS NOT NULL AND run_id IS NULL AND question IS NULL)
        OR (status IN ('ready','cancelled') AND run_id IS NOT NULL AND question IS NOT NULL))
);

CREATE TRIGGER cancel_gmail_intake AFTER DELETE ON gmail_approved_senders
BEGIN
    UPDATE runs SET status='failed' WHERE status='pending' AND run_id IN
        (SELECT run_id FROM gmail_intake WHERE mailbox=OLD.mailbox
         AND sender=OLD.address AND status='ready');
    UPDATE gmail_intake SET status='cancelled' WHERE mailbox=OLD.mailbox
        AND sender=OLD.address AND status='ready';
END;
