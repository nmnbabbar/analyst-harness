-- A worker without provider credentials may claim only known local requests.
ALTER TABLE jobs ADD COLUMN local_only INTEGER NOT NULL DEFAULT 0 CHECK(local_only IN (0,1));
