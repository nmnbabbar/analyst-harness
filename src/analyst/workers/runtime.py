"""Own all worker loops. No network calls at import time."""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from analyst.config import Settings
from analyst.sandbox.containers import cleanup
from analyst.storage.artifacts import ArtifactStore
from analyst.workers.analysis import process_one, recover

log = logging.getLogger("analyst.workers")


@dataclass
class Runtime:
    settings: Settings
    store: ArtifactStore
    stop: asyncio.Event = field(default_factory=asyncio.Event)
    tasks: list[asyncio.Task] = field(default_factory=list)

    async def loop(self, name: str, operation: Callable, interval: float):
        delay = interval
        while not self.stop.is_set():
            try:
                busy = await asyncio.to_thread(operation)
                delay = interval
                if busy and name != "gmail":
                    continue
            except Exception as exc:
                log.warning(
                    name + ".unavailable", extra={"error_type": type(exc).__name__}
                )
                delay = min(900, delay * 2)
            try:
                await asyncio.wait_for(self.stop.wait(), delay)
            except TimeoutError:
                pass

    def spawn(self, name: str, fn: Callable, seconds: float):
        self.tasks.append(asyncio.create_task(self.loop(name, fn, seconds), name=name))

    def start(self):
        self.start_worker(None)

    def start_worker(self, mailbox: str | None):
        recover(self.store.db, mailbox=mailbox)
        self.spawn("cleanup", lambda: cleanup(self.store.db, mailbox=mailbox), 60)
        self.spawn(
            "analysis",
            lambda: process_one(self.store, self.settings, mailbox=mailbox),
            0.5,
        )

    async def close(self):
        self.stop.set()
        await asyncio.gather(*self.tasks)
