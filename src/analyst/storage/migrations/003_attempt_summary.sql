-- Keep small previews local so the CLI can reload a result without running Docker again.
ALTER TABLE attempts ADD COLUMN summary_json TEXT;
