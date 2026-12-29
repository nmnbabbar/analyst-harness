import hashlib
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from analyst.contracts.records import Artifact, Run
from analyst.storage.db import connect, migrate

logger = logging.getLogger(__name__)


class StorageError(Exception):
    """Safe to show to the local operator."""


class ArtifactStore:
    def __init__(self, root: Path, max_bytes: int):
        self.db = root / "app.sqlite"
        self.files = root / "artifacts"
        self.max_bytes = max_bytes
        migrate(self.db)
        self.files.mkdir(exist_ok=True)

    def ingest(self, source: Path, run_id: UUID | None = None) -> Artifact:
        """Save an opaque input. A second file can join an existing run for reconciliation."""
        if not source.is_file() or source.suffix.lower() not in {".xlsx", ".csv"}:
            raise StorageError("Expected an existing .csv or .xlsx file")
        run = Run() if run_id is None else Run(run_id=run_id)
        if run_id is not None:
            with connect(self.db) as db:
                if (
                    db.execute(
                        "SELECT 1 FROM runs WHERE run_id=?", (str(run_id),)
                    ).fetchone()
                    is None
                ):
                    raise StorageError("Unknown run")
        digest = hashlib.sha256()
        size = 0
        with NamedTemporaryFile(dir=self.files, delete_on_close=False) as tmp:
            with source.open("rb") as stream:
                while chunk := stream.read(65536):
                    size += len(chunk)
                    if size > self.max_bytes:
                        raise StorageError("Input exceeds the configured size limit")
                    digest.update(chunk)
                    tmp.write(chunk)
            if size == 0:
                raise StorageError("Input is empty")
            tmp.close()
            record = Artifact(
                run_id=run.run_id,
                kind="input",
                file_type=source.suffix[1:].lower(),
                size_bytes=size,
                sha256=digest.hexdigest(),
            )
            target = self.files / str(record.artifact_id)
            # Hard linking the closed staging file publishes it without overwriting.
            target.hardlink_to(tmp.name)
            try:
                with connect(self.db) as db:
                    if run_id is None:
                        db.execute(
                            "INSERT INTO runs(run_id,status,created_at) VALUES(:run_id,:status,:created_at)",
                            run.model_dump(mode="json"),
                        )
                    self._insert(db, record)
            except Exception:
                target.unlink()
                raise
        logger.info(
            "input.stored",
            extra={"run_id": run.run_id, "artifact_id": record.artifact_id},
        )
        return record

    def _locate(self, run_id: UUID, artifact_id: UUID) -> tuple[Artifact, Path]:
        with connect(self.db) as db:
            row = db.execute(
                "SELECT * FROM artifacts WHERE run_id=? AND artifact_id=?",
                (str(run_id), str(artifact_id)),
            ).fetchone()
        if row is None:
            raise StorageError("Artifact not found in this run")
        record = Artifact.model_validate(dict(row))
        path = self.files / str(record.artifact_id)
        if (
            path.is_symlink()
            or not path.is_file()
            or path.stat().st_size != record.size_bytes
        ):
            raise StorageError("Stored file is missing or has changed")
        return record, path

    def verify(self, run_id: UUID, artifact_id: UUID) -> Artifact:
        record, path = self._locate(run_id, artifact_id)
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != record.sha256:
                raise StorageError("Stored file checksum mismatch")
        logger.debug(
            "input.verified", extra={"run_id": run_id, "artifact_id": artifact_id}
        )
        return record

    def read(self, run_id: UUID, artifact_id: UUID) -> tuple[Artifact, bytes]:
        """Check the exact bytes used by the caller, even after a file replacement."""
        record, path = self._locate(run_id, artifact_id)
        with path.open("rb") as stream:
            data = stream.read(self.max_bytes + 1)
        if (
            len(data) > self.max_bytes
            or hashlib.sha256(data).hexdigest() != record.sha256
        ):
            raise StorageError("Stored file changed during read")
        return record, data

    def export(self, run_id: UUID, artifact_id: UUID, target: Path) -> None:
        record, data = self.read(run_id, artifact_id)
        if record.kind != "verified" or target.suffix.lower() != "." + record.file_type:
            raise StorageError(
                "Select an approved result and a matching file extension"
            )
        with target.open("xb") as stream:
            stream.write(data)

    @staticmethod
    def _insert(db: sqlite3.Connection, record: Artifact) -> None:
        db.execute(
            """INSERT INTO artifacts(artifact_id,run_id,kind,file_type,size_bytes,sha256,created_at)
            VALUES(:artifact_id,:run_id,:kind,:file_type,:size_bytes,:sha256,:created_at)""",
            record.model_dump(mode="json"),
        )

    @contextmanager
    def input_batch(
        self,
        inputs: list[tuple[str, bytes]],
        *,
        alternative: list[tuple[str, bytes]] | None = None,
    ) -> Iterator[tuple[sqlite3.Connection, Run]]:
        """Commit a new input set and its caller's ownership record together."""
        if not inputs or sum(len(data) for _, data in inputs) > self.max_bytes:
            raise StorageError("Input batch outside size limit")
        if alternative:
            if sum(len(data) for _, data in alternative) > self.max_bytes:
                raise StorageError("Alternative outside size limit")
            inputs = [*inputs, *alternative]
        run = Run()
        created = []
        try:
            with connect(self.db) as db:
                db.execute(
                    "INSERT INTO runs(run_id,status,created_at) VALUES(:run_id,:status,:created_at)",
                    run.model_dump(mode="json"),
                )
                for kind, data in inputs:
                    if kind not in {"csv", "xlsx"} or not data:
                        raise StorageError("Invalid input")
                    record = Artifact(
                        run_id=run.run_id,
                        kind="input",
                        file_type=kind,
                        size_bytes=len(data),
                        sha256=hashlib.sha256(data).hexdigest(),
                    )
                    target = self.files / str(record.artifact_id)
                    with target.open("xb") as stream:
                        created.append(target)
                        stream.write(data)
                    self._insert(db, record)
                yield db, run
        except BaseException:
            for target in created:
                target.unlink(missing_ok=True)
            raise

    @contextmanager
    def publish(
        self, run_id: UUID, file_type: str, data: bytes, *, checked: bool = False
    ) -> Iterator[tuple[sqlite3.Connection, Artifact]]:
        """Commit derived metadata and the associated attempt change together."""
        if not data or len(data) > self.max_bytes:
            raise StorageError("Artifact outside size limit")
        if checked and file_type not in {"parquet", "png", "xlsx"}:
            raise StorageError("Unsupported recipe output")
        if not checked and file_type not in {"py", "sql", "json", "parquet"}:
            raise StorageError("Unsupported execution artifact")
        record = Artifact(
            run_id=run_id,
            file_type=file_type,
            kind="verified"
            if checked
            else ("candidate" if file_type == "parquet" else "input"),
            size_bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
        )
        target = self.files / str(record.artifact_id)
        with NamedTemporaryFile(dir=self.files, delete_on_close=False) as tmp:
            tmp.write(data)
            tmp.close()
            target.hardlink_to(tmp.name)
            try:
                with connect(self.db) as db:
                    self._insert(db, record)
                    yield db, record
            except BaseException:
                target.unlink()
                raise
