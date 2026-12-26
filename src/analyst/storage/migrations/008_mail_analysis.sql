-- Intake eligibility and graph progress are separate. A waiting run is pending
-- in the shared runs table but must never be dispatched as a new request.
ALTER TABLE gmail_intake ADD COLUMN analysis_status TEXT
    CHECK (analysis_status IN ('running','waiting','completed','failed'));

CREATE INDEX gmail_dispatch ON gmail_intake(mailbox,status,analysis_status);

DROP TRIGGER cancel_gmail_intake;
CREATE TRIGGER cancel_gmail_intake AFTER DELETE ON gmail_approved_senders
BEGIN
    UPDATE runs SET status='failed' WHERE status='pending' AND run_id IN
        (SELECT run_id FROM gmail_intake WHERE mailbox=OLD.mailbox
         AND sender=OLD.address AND status='ready');
    UPDATE gmail_intake SET status='cancelled' WHERE mailbox=OLD.mailbox
        AND sender=OLD.address AND status='ready'
        AND (analysis_status IS NULL OR analysis_status IN ('running','waiting'));
END;

-- Only the original attachments may become data0, data1, ... for a mail run.
CREATE TRIGGER seal_mail_inputs BEFORE INSERT ON artifacts
WHEN NEW.kind='input' AND NEW.file_type IN ('csv','xlsx')
    AND EXISTS (SELECT 1 FROM gmail_intake WHERE run_id=NEW.run_id)
BEGIN
    SELECT RAISE(ABORT,'Email inputs are sealed');
END;
