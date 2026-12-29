-- Preparation can finish before the sandbox creates its attempts row.
ALTER TABLE events ADD COLUMN attempt_id TEXT;
ALTER TABLE events ADD COLUMN revision INTEGER;
ALTER TABLE events ADD COLUMN step_index INTEGER;
