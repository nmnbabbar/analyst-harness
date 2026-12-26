import argparse
import asyncio
import logging
import sqlite3
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError

from analyst.checks.policy import OPERATIONS
from analyst.config import Settings
from analyst.contracts.execution import ExecutionFailure
from analyst.graph.commands import add_agent_commands, agent_command
from analyst.logging_config import configure_logging
from analyst.sandbox.docker import DockerSandbox
from analyst.sandbox.service import ExecutionService
from analyst.storage.artifacts import ArtifactStore, StorageError
from analyst.tools.commands import add_commands, list_tools, run_tool


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="analyst")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="Initialize or migrate local storage")
    ingest = commands.add_parser("ingest", help="Register a local CSV or XLSX")
    ingest.add_argument("source", type=Path)
    ingest.add_argument("--run-id", type=UUID, help="Add an input to an existing run")
    add_commands(commands)
    add_agent_commands(commands)
    gmail = commands.add_parser(
        "gmail", help="Manage the analyst inbox and private replies"
    )
    mail = gmail.add_subparsers(dest="action", required=True)
    auth = mail.add_parser("auth", help="Authorize a Google Desktop OAuth client")
    auth.add_argument("client", type=Path)
    access = auth.add_mutually_exclusive_group()
    access.add_argument(
        "--read",
        action="store_true",
        help="Request read-only message and attachment access",
    )
    access.add_argument(
        "--send", action="store_true", help="Request Gmail read and send access"
    )
    reply = mail.add_parser(
        "reply", help="Preview one private reply locally by default"
    )
    reply.add_argument("run_id", type=UUID)
    mode = reply.add_mutually_exclusive_group()
    mode.add_argument(
        "--send",
        action="store_true",
        help="Send this one reply or reconcile a previous attempt",
    )
    mode.add_argument(
        "--verify", action="store_true", help="Check the Sent copy without sending"
    )
    intake = mail.add_parser(
        "ingest", help="Sync and stage approved requests without analysis"
    )
    intake.add_argument("--watch", action="store_true", help="Repeat every 60 seconds")
    analyze = mail.add_parser(
        "analyze", help="Analyze ready, previously staged email requests"
    )
    analyze.add_argument("--run-id", type=UUID, help="Process only this staged request")
    analyze.add_argument("--check", choices=[op for op in OPERATIONS if op != "spikes"])
    analyze.add_argument("--column")
    analyze.add_argument("--sheet")
    analyze.set_defaults(allow_code=False, report=None)
    process = mail.add_parser("process", help="Sync, ingest and analyze approved email")
    process.add_argument("--watch", action="store_true", help="Repeat every 60 seconds")
    process.add_argument(
        "--reply",
        action="store_true",
        help="Also send private replies for newly completed analyses",
    )
    sync = mail.add_parser("sync", help="Discover inbox messages without opening them")
    sync.add_argument("--watch", action="store_true", help="Repeat every 60 seconds")
    senders = mail.add_parser(
        "senders", help="Manage approved workflow senders locally"
    )
    actions = senders.add_subparsers(dest="operation", required=True)
    actions.add_parser("list", help="List approved addresses")
    actions.add_parser("add", help="Approve future requests").add_argument("address")
    actions.add_parser(
        "remove", help="Revoke access and cancel pending requests"
    ).add_argument("address")
    verify = commands.add_parser("verify", help="Verify stored file integrity")
    verify.add_argument("run_id", type=UUID)
    verify.add_argument("artifact_id", type=UUID)
    execute = commands.add_parser(
        "execute", help="Run a script in the offline Docker image"
    )
    execute.add_argument("run_id", type=UUID)
    execute.add_argument("artifact_id", type=UUID)
    execute.add_argument("script", type=Path)
    execute.add_argument(
        "--timeout", type=int, choices=range(1, 31), default=30, metavar="SECONDS"
    )
    args = parser.parse_args(argv)
    if args.command == "tools":
        list_tools()
        return 0
    configure_logging("INFO")
    log = logging.getLogger("analyst")
    try:
        settings = Settings()
        configure_logging(settings.log_level)
        store = ArtifactStore(settings.data_dir.resolve(), settings.max_artifact_bytes)
        if args.command == "gmail":
            from analyst.gmail.commands import gmail_command

            return gmail_command(store, settings, args)
        if args.command in {"ask", "resume", "status"}:
            return agent_command(
                ExecutionService(store, DockerSandbox()), settings, args
            )
        if args.command == "init":
            log.info("storage.ready")
            return 0
        if args.command == "tool":
            return run_tool(ExecutionService(store, DockerSandbox()), args)
        if args.command == "execute":
            service = ExecutionService(store, DockerSandbox())
            request = service.prepare(
                args.run_id, (args.artifact_id,), args.script, args.timeout
            )
            result = asyncio.run(service.run(request))
            print(result.model_dump_json())
            return int(isinstance(result, ExecutionFailure))
        if args.command == "ingest":
            record = store.ingest(args.source, args.run_id)
        else:
            record = store.verify(args.run_id, args.artifact_id)
        print(record.model_dump_json())
        return 0
    except StorageError as exc:
        log.error(str(exc))
    except (OSError, sqlite3.Error, ValidationError, RuntimeError) as exc:
        log.error("command.failed", extra={"error_type": type(exc).__name__})
    return 1
