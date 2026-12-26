"""CLI adapter. Keep argument parsing separate from the execution service."""

import argparse
import asyncio
import json
from pathlib import Path
from typing import get_origin
from uuid import UUID

from langsmith import tracing_context

from analyst.contracts.execution import ExecutionFailure
from analyst.sandbox.service import ExecutionService
from analyst.storage.artifacts import StorageError
from analyst.tools.registry import TOOLS, lookup
from analyst.tools.results import ToolResult


def add_commands(commands):
    commands.add_parser("tools", help="List tool names, descriptions and input schemas")
    tool = commands.add_parser("tool", help="Run a registered analysis tool")
    tool.add_argument("name", choices=sorted(TOOLS))
    tool.add_argument("run_id", type=UUID)
    tool.add_argument("inputs", type=UUID, nargs="+", metavar="ARTIFACT_ID")
    tool.add_argument(
        "--arg",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="Repeat for additional values or list items",
    )
    tool.add_argument("--save", type=Path, help="Copy a built-in result to a new file")


def parameters(name: str, items: list[str]) -> dict:
    fields = lookup(name).args_schema.model_fields
    params = {}
    for item in items:
        key, sep, value = item.partition("=")
        if not sep or key not in fields:
            raise ValueError("Use a registered argument in NAME=VALUE format")
        annotation = fields[key].annotation
        if get_origin(annotation) is list:
            params.setdefault(key, []).append(value)
            continue
        if key in params:
            raise ValueError("Duplicate argument")
        if annotation is bool:
            if value.lower() not in {"true", "false"}:
                raise ValueError("Expected true or false")
            value = value.lower() == "true"
        params[key] = value
    return params


def run_tool(service: ExecutionService, args: argparse.Namespace) -> int:
    spec = lookup(args.name)
    if args.save:
        if spec.backend != "recipe" or args.save.suffix.lower() != "." + spec.output:
            raise StorageError(
                "Select a built-in tool and the correct output extension"
            )
        if args.save.exists():
            raise StorageError("Output file already exists")
    # Standalone commands have no redacting graph tracer.
    try:
        with tracing_context(enabled=False):
            request = service.prepare_tool(
                args.run_id,
                tuple(args.inputs),
                args.name,
                parameters(args.name, args.arg),
            )
    except ValueError as exc:
        # Validation errors may contain cell values or code. Keep those out of logs.
        raise StorageError(
            "Invalid tool parameters or input count. See analyst tools"
        ) from exc
    result = asyncio.run(service.run(request))
    if isinstance(result, ToolResult) and args.save:
        service.store.export(args.run_id, result.artifact_id, args.save)
    print(result.model_dump_json(exclude_none=True))
    return int(isinstance(result, ExecutionFailure))


def list_tools():
    print(json.dumps([tool.catalog_entry() for tool in TOOLS.values()], indent=2))
