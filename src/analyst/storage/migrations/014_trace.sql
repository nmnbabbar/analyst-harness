-- Older events have no measured timings or tool metadata.
ALTER TABLE events ADD COLUMN recorded_ms INTEGER;
ALTER TABLE events ADD COLUMN duration_ms INTEGER;
ALTER TABLE events ADD COLUMN tool TEXT;
ALTER TABLE events ADD COLUMN rule TEXT;
ALTER TABLE events ADD COLUMN reason TEXT;
ALTER TABLE events ADD COLUMN retry INTEGER;
