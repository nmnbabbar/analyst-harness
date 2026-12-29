import asyncio
import logging
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Protocol
from uuid import UUID, uuid4

from analyst.contracts.execution import (
    ExecutionFailure,
    ExecutionRequest,
    ExecutionResult,
)
from analyst.logging_config import trace
from analyst.sandbox.docker import SandboxError
from analyst.sandbox.protocol import HEADER_ALLOWANCE, MAX_OUTPUT_BYTES
from analyst.sandbox.reuse import committed
from analyst.sandbox.staging import TABLE_TYPES, stage
from analyst.storage import attempts
from analyst.storage.artifacts import ArtifactStore, StorageError
from analyst.tools.registry import AnalysisTool, lookup
from analyst.tools.results import RecipeRejected, ToolResult, unpack

MAX_SCRIPT_BYTES = 64 * 1024


def elapsed_ms(start: float) -> int:
    return int((monotonic() - start) * 1000)


class SandboxProvider(Protocol):
    async def execute(self, directory: Path, seconds: int, limit: int) -> bytes: ...


class ExecutionService:
    def __init__(self, store: ArtifactStore, provider: SandboxProvider):
        self.store = store
        self.provider = provider

    def prepare(
        self, run_id: UUID, inputs: tuple[UUID, ...], script: Path, seconds: int = 30
    ) -> ExecutionRequest:
        extension = script.suffix.lower().lstrip(".")
        if extension not in {"py", "sql"} or not script.is_file():
            raise StorageError("Expected a Python or SQL script")
        with script.open("rb") as stream:
            source = stream.read(MAX_SCRIPT_BYTES + 1)
        return self._request(run_id, inputs, extension, source, seconds)

    def prepare_tool(
        self,
        run_id: UUID,
        inputs: tuple[UUID, ...],
        name: str,
        arguments: dict,
        seconds: int = 30,
    ) -> ExecutionRequest:
        # Validate the tool before passing it to the sandbox.
        extension, source = lookup(name).compile_job(arguments, len(inputs))
        return self._request(run_id, inputs, extension, source, seconds)

    def _request(
        self,
        run_id: UUID,
        inputs: tuple[UUID, ...],
        extension: str,
        source: bytes,
        seconds: int,
    ) -> ExecutionRequest:
        for key in inputs:
            item = self.store.verify(run_id, key)
            if item.kind == "candidate" or item.file_type not in TABLE_TYPES:
                raise StorageError("Expected an approved table input")
        if len(source) > MAX_SCRIPT_BYTES:
            raise StorageError("Script exceeds 64 KiB")
        with self.store.publish(run_id, extension, source) as (_, code):
            return ExecutionRequest(
                run_id=run_id,
                attempt_id=uuid4(),
                input_ids=inputs,
                code_id=code.artifact_id,
                timeout_seconds=seconds,
            )

    async def run(
        self, request: ExecutionRequest, *, quarantine: bool = False
    ) -> ExecutionResult | ExecutionFailure | ToolResult:
        saved = committed(self.store, request, quarantine)
        if saved is not None:
            trace("sandbox.output_reused", run_id=request.run_id)
            return saved
        attempts.begin(self.store.db, request)
        start = monotonic()
        detail = None
        error = "execution_error"
        try:
            with TemporaryDirectory(dir=self.store.db.parent) as temp:
                folder = Path(temp).resolve()
                tool = stage(self.store, request, folder)
                trace(
                    "sandbox.staged",
                    level=logging.DEBUG,
                    run_id=request.run_id,
                    tool=tool.name if tool else "generated",
                    inputs=len(request.input_ids),
                )
                limit = self.output_limit
                data = await self.provider.execute(
                    folder,
                    request.timeout_seconds,
                    limit + HEADER_ALLOWANCE if tool else limit,
                )
            return self._publish(request, tool, data, start, quarantine)
        except RecipeRejected as exc:
            detail = str(exc)
            error = "invalid_arguments"
        except TimeoutError:
            error = "timeout"
        except OSError:
            error = "unavailable"
        except StorageError:
            error = "invalid_output"
        except (asyncio.CancelledError, sqlite3.Error):
            attempts.fail(self.store.db, request.attempt_id, elapsed_ms(start), error)
            raise
        except SandboxError as exc:
            error = str(exc)
        attempts.fail(self.store.db, request.attempt_id, elapsed_ms(start), error)
        return ExecutionFailure(
            attempt_id=request.attempt_id, error_code=error, detail=detail
        )

    @property
    def output_limit(self) -> int:
        return min(self.store.max_bytes, MAX_OUTPUT_BYTES)

    def _publish(
        self,
        request: ExecutionRequest,
        tool: AnalysisTool | None,
        data: bytes,
        start: float,
        quarantine: bool,
    ) -> ExecutionResult | ToolResult:
        # Only the image's fixed recipes can publish structurally checked tables.
        # User-supplied Python and SQL always return quarantined candidates.
        kind = tool.output if tool else "parquet"
        summary = None
        if tool:
            output = unpack(data, kind, self.output_limit)
            data = output.data
            if not quarantine:
                summary = output.summary
        duration = elapsed_ms(start)
        # A requested numerical check also holds back a built-in calculation.
        release = summary is not None
        with self.store.publish(request.run_id, kind, data, checked=release) as (
            db,
            item,
        ):
            attempts.succeed(
                db,
                request.attempt_id,
                duration,
                item.artifact_id,
                summary.model_dump_json() if summary else None,
            )
        trace(
            "sandbox.published" if release else "sandbox.quarantined",
            level=logging.DEBUG,
            run_id=request.run_id,
            artifact_id=item.artifact_id,
            kind=kind,
            bytes=len(data),
            duration_ms=duration,
        )
        if release:
            return ToolResult(
                attempt_id=request.attempt_id,
                duration_ms=duration,
                artifact_id=item.artifact_id,
                file_type=kind,
                summary=summary,
            )
        return ExecutionResult(
            attempt_id=request.attempt_id,
            duration_ms=duration,
            candidate_id=item.artifact_id,
        )
