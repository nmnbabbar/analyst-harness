"""Run one job with the local Docker CLI. Never invoke a shell."""

import asyncio
from contextlib import suppress
from pathlib import Path

from analyst.sandbox import containers

IMAGE = "analyst-sandbox:phase5"


class SandboxError(Exception):
    """Stable failure code safe to persist."""


async def read_frame(
    stream: asyncio.StreamReader, limit: int, *, recipe: bool = False
) -> bytes:
    try:
        size = int.from_bytes(await stream.readexactly(8), "big")
        if not 12 <= size <= limit:
            raise SandboxError("invalid_output")
        data = await stream.readexactly(size)
        # Recipe frames carry metadata before the file. The service checks that format.
        if not recipe and (data[:4] != b"PAR1" or data[-4:] != b"PAR1"):
            raise SandboxError("invalid_output")
        if await stream.read(1):
            raise SandboxError("invalid_output")
        return data
    except asyncio.IncompleteReadError as exc:
        raise SandboxError(
            "execution_error" if not exc.partial else "invalid_output"
        ) from exc


async def control(*args: str) -> None:
    process = await asyncio.create_subprocess_exec(
        "docker",
        *args,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        if await asyncio.wait_for(process.wait(), 20):
            raise SandboxError("unavailable")
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


class DockerSandbox:
    def __init__(self, path: Path | None = None, run: str | None = None):
        self.path = path if run else None
        self.run = run

    async def execute(self, directory: Path, seconds: int, limit: int) -> bytes:
        token = containers.reserve(self.path, self.run)
        name = f"analyst-{token}"
        # The only host mount is a read-only copy of the authorized inputs.
        options = (
            "create",
            "--name",
            name,
            "--label",
            f"{containers.LABEL}={token}",
            "--pull=never",
            "--network=none",
            "--read-only",
            "--user=10001:10001",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--memory=1g",
            "--memory-swap=1g",
            "--pids-limit=64",
            "--cpus=1",
            "--log-driver=none",
            "--tmpfs",
            "/work:rw,noexec,nosuid,nodev,size=128m,uid=10001,gid=10001",
            "--mount",
            f"type=bind,src={directory},dst=/input,readonly",
            IMAGE,
        )
        try:
            await control(*options)
        except (TimeoutError, asyncio.CancelledError):
            # The daemon may have created the named container before the client stopped.
            with suppress(SandboxError):
                await control("rm", "--force", name)
            raise
        try:
            async with asyncio.timeout(seconds):
                return await self._collect(
                    name, limit, recipe=(directory / "task.json").exists()
                )
        finally:
            await control("rm", "--force", name)
            containers.release(self.path, token)

    async def _collect(self, name: str, limit: int, *, recipe: bool) -> bytes:
        proc = await asyncio.create_subprocess_exec(
            "docker",
            "start",
            "--attach",
            name,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            data = await read_frame(proc.stdout, limit, recipe=recipe)
            if await proc.wait():
                raise SandboxError("execution_error")
            return data
        finally:
            if proc.returncode is None:
                proc.kill()
                # Drain the pipe after killing the client so wait cannot deadlock.
                await proc.communicate()
