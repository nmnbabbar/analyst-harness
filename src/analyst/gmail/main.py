"""Run the Gmail service or issue one local mailbox command."""

import argparse
import asyncio
import json
import sys
from uuid import UUID

from pydantic import ValidationError

from analyst.checks.policy import Rule
from analyst.config import Settings
from analyst.gmail import senders
from analyst.gmail.auth import MailError, mailbox_key
from analyst.gmail.runtime import GmailRuntime
from analyst.logging_config import configure_logging, trace
from analyst.services import mail
from analyst.services.requests import Conflict, enqueue_mail
from analyst.storage.artifacts import ArtifactStore, StorageError


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action")
    commands.add_parser(
        "run", help="Process queued Gmail jobs and enabled mailbox tasks (default)"
    )
    commands.add_parser("status", help="Check the configured Google account")
    commands.add_parser("connect").add_argument(
        "access", choices=["metadata", "read", "send"]
    )
    commands.add_parser("senders")
    for name in ("approve", "revoke"):
        commands.add_parser(name).add_argument("address")
    commands.add_parser("poll").add_argument(
        "mode", choices=["sync", "stage", "queue"], nargs="?", default="stage"
    )
    start = commands.add_parser("start", help="Queue a staged analysis")
    start.add_argument("run", type=UUID)
    start.add_argument(
        "--check", choices=["sum", "mean", "median", "count", "min", "max"]
    )
    start.add_argument("--column")
    start.add_argument("--sheet")
    for name in ("preview", "send", "verify"):
        commands.add_parser(name).add_argument("run", type=UUID)
    return cli


async def serve(runtime: GmailRuntime):
    runtime.start()
    trace("gmail.started")
    try:
        await runtime.stop.wait()
    finally:
        await runtime.close()
        trace("gmail.stopped")


def command(args, settings: Settings, store: ArtifactStore):
    action = args.action
    box = mailbox_key(settings.gmail_mailbox)
    if action in (None, "run"):
        if not settings.gmail_polling:
            print("Polling is off. Processing queued Gmail jobs only.", file=sys.stderr)
        if not settings.model_configured:
            print(
                "Gemini is not configured. Model-dependent jobs will stay queued.",
                file=sys.stderr,
            )
        return asyncio.run(serve(GmailRuntime(settings, store)))
    if action == "status":
        return mail.connection(settings)
    if action == "connect":
        return mail.authorize(settings, args.access)
    if action == "senders":
        return senders.approved(store.db, box)
    if action in ("approve", "revoke"):
        return {
            "changed": senders.change(
                store.db, box, args.address, allow=action == "approve"
            )
        }
    if action == "poll":
        return mail.poll(store, settings, args.mode)
    if action == "start":
        if bool(args.check) != bool(args.column) or (args.sheet and not args.check):
            raise MailError("gmail.provide_check_and_column")
        rule = (
            Rule(kind=args.check, column=args.column, sheet=args.sheet)
            if args.check
            else None
        )
        enqueue_mail(store.db, box, str(args.run), rule)
        return {"run_id": str(args.run), "status": "queued"}
    if action == "preview":
        return mail.preview(store, settings, args.run)
    if action in ("send", "verify"):
        return mail.reply(store, settings, args.run, verify=action == "verify")
    raise ValueError("Unknown command")


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        settings = Settings()
        configure_logging(settings.log_level, settings.log_format)
        result = command(
            args,
            settings,
            ArtifactStore(settings.data_dir.resolve(), settings.max_artifact_bytes),
        )
        if result is not None:
            print(json.dumps(result))
        return 0
    except KeyboardInterrupt:
        return 0
    except MailError as exc:
        print(str(exc), file=sys.stderr)
    except (Conflict, StorageError):
        print(
            "Request unavailable. Check the run, mailbox and approval.", file=sys.stderr
        )
    except ValidationError:
        print("Check the configuration and command arguments.", file=sys.stderr)
    except Exception:
        print(
            "Gmail command failed. Check connectivity and account access.",
            file=sys.stderr,
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())
