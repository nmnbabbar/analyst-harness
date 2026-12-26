"""Translate local CLI input into a new run or a reply to a pending question."""

import argparse
import asyncio
import json
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError

from analyst.checks.policy import OPERATIONS, Rule
from analyst.config import Settings
from analyst.reporting.render import render
from analyst.sandbox.service import ExecutionService
from analyst.storage.artifacts import StorageError


def add_agent_commands(commands):
    ask = commands.add_parser("ask", help="Plan and run an analysis with Gemini")
    ask.add_argument("question")
    ask.add_argument("files", nargs="+", type=Path)
    ask.add_argument(
        "--check",
        choices=OPERATIONS,
        help="Independently check a whole-column calculation or daily ticket spikes",
    )
    ask.add_argument("--column", help="Source column for a scalar check")
    ask.add_argument("--sheet", help="Source worksheet for a scalar check")
    ask.add_argument(
        "--allow-code",
        action="store_true",
        help="Allow sandboxed Python or SQL",
    )
    resume = commands.add_parser("resume", help="Answer a pending question")
    resume.add_argument("run_id", type=UUID)
    resume.add_argument("answer")
    status = commands.add_parser(
        "status", help="Read a saved analysis without calling Gemini"
    )
    status.add_argument("run_id", type=UUID)
    for command in (ask, resume):
        command.add_argument(
            "--trace-content",
            action="store_true",
            help="Include inputs and outputs in LangSmith for this call. Use only with non-sensitive data.",
        )
    for command in (ask, resume, status):
        command.add_argument(
            "--report", type=Path, help="Write a local HTML report from saved checks"
        )
        command.add_argument(
            "--save", type=Path, help="Copy the final eligible result to a new file"
        )


def selected_rule(args):
    if not args.check:
        if args.column or args.sheet or args.report:
            raise StorageError("Select --check for the calculation to verify")
        return None
    if args.check == "spikes" and not args.allow_code:
        raise StorageError("The spike calculation requires --allow-code")
    try:
        return Rule(kind=args.check, column=args.column, sheet=args.sheet).model_dump()
    except ValidationError:
        raise StorageError(
            "Use --column with a scalar check. Omit --column and --sheet for spikes"
        ) from None


async def run(
    service: ExecutionService, settings: Settings, args: argparse.Namespace
) -> dict:
    # Load LangGraph only for the agent commands.
    from analyst.graph.session import invoke, start
    from analyst.models.gemini import Gemini

    if args.command == "status":
        return await invoke(service, None, run_id=args.run_id)
    if args.trace_content:
        settings = settings.model_copy(update={"trace_content": True})
    key = settings.gemini_api_key
    if not key or not key.get_secret_value().strip():
        raise StorageError("Set GEMINI_API_KEY in the environment or .env")
    message = (args.question if args.command == "ask" else args.answer).strip()
    if not 1 <= len(message) <= 2000:
        raise StorageError("Use 1 to 2000 characters")
    async with Gemini(key, settings.gemini_model) as model:
        if args.command == "ask":
            initial = start(
                service.store, message, args.files, args.allow_code, selected_rule(args)
            )
            return await invoke(service, model, settings=settings, initial=initial)
        return await invoke(
            service, model, settings=settings, run_id=args.run_id, answer=message
        )


def agent_command(
    service: ExecutionService, settings: Settings, args: argparse.Namespace
) -> int:
    if args.report and args.report.suffix.lower() != ".html":
        raise StorageError("Use an .html report filename")
    if any(path and path.exists() for path in (args.save, args.report)):
        raise StorageError("Output file already exists")
    result = asyncio.run(run(service, settings, args))
    print(json.dumps(result, allow_nan=False))
    if args.report and result["status"] in {"completed", "failed"}:
        html = render(result)
        with args.report.open("x", encoding="utf-8") as stream:
            stream.write(html)
    if args.save and result["status"] == "completed":
        last = result["outputs"][-1]
        service.store.export(
            UUID(result["run_id"]), UUID(last["artifact_id"]), args.save
        )
    return int(result["status"] == "failed")
