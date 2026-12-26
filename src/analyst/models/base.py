from typing import Protocol


class ModelError(Exception):
    """A short error code. Never pass through response bodies or headers."""


class Model(Protocol):
    async def generate(self, instruction: str, context: dict, schema: dict) -> dict: ...
