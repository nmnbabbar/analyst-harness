import sqlite3
from uuid import uuid4

import pytest

from analyst.storage import db
from analyst.storage.artifacts import ArtifactStore, StorageError


@pytest.fixture
def store(tmp_path):
    return ArtifactStore(tmp_path / "var", max_bytes=8)


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "input.csv"
    path.write_bytes(b"count\n1\n")
    return path


def test_restart_and_snapshot(store, source):
    first = store.ingest(source)
    source.write_bytes(b"count\n2\n")
    second = store.ingest(source)
    assert second.sha256 != first.sha256
    reopened = ArtifactStore(store.db.parent, max_bytes=8)
    assert reopened.verify(first.run_id, first.artifact_id) == first
    assert first.file_type == "csv"


def test_reject_wrong_run(store, source):
    record = store.ingest(source)
    with pytest.raises(StorageError, match="not found"):
        store.verify(uuid4(), record.artifact_id)


@pytest.mark.parametrize("payload", [None, b"count\n9\n", b"truncated"])
def test_missing_or_changed(store, source, payload):
    record = store.ingest(source)
    file = store.files / str(record.artifact_id)
    if payload is None:
        file.unlink()
    else:
        file.write_bytes(payload)
    with pytest.raises(StorageError):
        store.verify(record.run_id, record.artifact_id)


@pytest.mark.parametrize("payload", [b"", b"123456789"])
def test_size_limits_clean_staging(store, source, payload):
    source.write_bytes(payload)
    with pytest.raises(StorageError):
        store.ingest(source)
    assert not list(store.files.iterdir())


def test_reject_unsupported_type(store, source):
    with pytest.raises(StorageError):
        store.ingest(source.rename(source.with_suffix(".exe")))


def test_failed_insert_rolls_back_files_and_run(store, source):
    with db.connect(store.db) as con:
        con.execute("""CREATE TRIGGER refuse BEFORE INSERT ON artifacts
          BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        store.ingest(source)
    assert not list(store.files.iterdir())
    with db.connect(store.db) as con:
        assert con.execute("SELECT count(*) FROM runs").fetchone()[0] == 0


def test_migration_rollback(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "MIGRATIONS", tmp_path)
    (tmp_path / "001_bad.sql").write_text("CREATE TABLE temp1(id INT); INVALID;")
    path = tmp_path / "test.sqlite"
    with pytest.raises(sqlite3.OperationalError):
        db.migrate(path)
    with db.connect(path) as con:
        assert not con.execute(
            "SELECT name FROM sqlite_master WHERE name='temp1'"
        ).fetchall()
        assert con.execute("PRAGMA user_version").fetchone()[0] == 0


def test_newer_db_refused(store):
    with db.connect(store.db) as con:
        con.execute("PRAGMA user_version=99")
    with pytest.raises(RuntimeError):
        db.migrate(store.db)


def test_export_requires_approval_and_matching_extension(store, source, tmp_path):
    run = store.ingest(source).run_id
    target = tmp_path / "result.parquet"
    with store.publish(run, "parquet", b"sample") as (_, candidate):
        pass
    with pytest.raises(StorageError):
        store.export(run, candidate.artifact_id, target)
    assert not target.exists()

    with store.publish(run, "parquet", b"sample", checked=True) as (_, approved):
        pass
    with pytest.raises(StorageError):
        store.export(run, approved.artifact_id, target.with_suffix(".xlsx"))
    store.export(run, approved.artifact_id, target)
    assert target.read_bytes() == b"sample"
    with pytest.raises(FileExistsError):
        store.export(run, approved.artifact_id, target)


def test_read_checks_actual_bytes(store, source):
    item = store.ingest(source)
    (store.files / str(item.artifact_id)).write_bytes(b"count\n9\n")
    with pytest.raises(StorageError):
        store.read(item.run_id, item.artifact_id)
