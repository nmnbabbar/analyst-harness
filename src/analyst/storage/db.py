import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

MIGRATIONS = Path(__file__).with_name("migrations")


@contextmanager
def connect(path: Path) -> Iterator[sqlite3.Connection]:
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys = ON")
        with db:
            yield db
    finally:
        db.close()


def migrate(path: Path) -> None:
    """Apply ordered SQL files atomically. Scripts must leave transaction control to the caller."""
    path.parent.mkdir(parents=True, exist_ok=True)
    scripts = sorted(MIGRATIONS.glob("*.sql"))
    with connect(path) as db:
        # Legacy sqlite3 executescript commits pending transactions, so use
        # explicit SQL transaction control throughout the migration.
        db.autocommit = True
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if not scripts or version > len(scripts):
            raise RuntimeError("Missing migrations or unsupported database version")
        for number, script in enumerate(scripts, start=1):
            if not script.name.startswith(f"{number:03}_"):
                raise RuntimeError("Migration numbering must be contiguous")
            if number > version:
                db.executescript(script.read_text(encoding="utf-8"))
                db.execute(f"PRAGMA user_version = {number}")
        db.execute("COMMIT")
