import argparse
import json
import logging
import time
from pathlib import Path
from uuid import UUID

from google.auth.exceptions import RefreshError, TransportError
from google.auth.transport.requests import AuthorizedSession

from analyst.config import Settings
from analyst.gmail import auth, senders
from analyst.gmail.api import Gmail, TemporaryFailure
from analyst.gmail.auth import MailError, mailbox_key
from analyst.gmail.intake import ingest
from analyst.gmail.sync import sync
from analyst.graph.commands import selected_rule
from analyst.storage.artifacts import ArtifactStore, StorageError

log = logging.getLogger("analyst.gmail")


def poll(
    path: Path,
    mailbox: str,
    gmail: Gmail,
    watch: bool,
    *,
    store: ArtifactStore | None = None,
    analysis: Settings | None = None,
    reply: bool = False,
) -> int:
    delay = 60
    while True:
        try:
            result = sync(path, mailbox, gmail)
            if store is not None:
                result.update(ingest(store, mailbox, gmail))
                if analysis is not None:
                    from analyst.gmail.analysis import analyze

                    result["analyses"] = analyze(store, analysis, mailbox)
                    if reply:
                        from analyst.gmail.replies import deliver

                        for item in result["analyses"]:
                            if item["status"] == "completed":
                                try:
                                    item["reply"] = deliver(
                                        store,
                                        gmail,
                                        analysis.gmail_mailbox,
                                        UUID(item["run_id"]),
                                    )["status"]
                                except (MailError, StorageError) as exc:
                                    item["reply"] = str(exc)
            print(json.dumps(result), flush=True)
            delay = 60
        except (TemporaryFailure, TransportError):
            if not watch:
                raise MailError("gmail.unavailable") from None
            log.warning("gmail.retry_later")
            delay = min(900, delay * 2)
        if not watch:
            return int(
                any(
                    item["status"] == "failed"
                    or item.get("reply", "sent")
                    not in {"sent", "verified", "already_sent"}
                    for item in result.get("analyses", [])
                )
            )
        time.sleep(delay)


def gmail_command(
    store: ArtifactStore, settings: Settings, args: argparse.Namespace
) -> int:
    path = store.db
    address = settings.gmail_mailbox
    try:
        mailbox = mailbox_key(address)
        if args.action == "senders":
            if args.operation == "list":
                print(json.dumps({"approved_senders": senders.approved(path, mailbox)}))
            else:
                changed = senders.change(
                    path, mailbox, args.address, allow=args.operation == "add"
                )
                print(json.dumps({"changed": changed}))
        elif args.action == "analyze":
            from analyst.gmail.analysis import analyze

            results = analyze(
                store, settings, mailbox, args.run_id, selected_rule(args)
            )
            print(json.dumps({"analyses": results}))
            return int(any(item["status"] == "failed" for item in results))
        elif args.action == "auth":
            credentials = auth.authorize(
                args.client, address, read=args.read, send=args.send
            )
            with AuthorizedSession(credentials) as session:
                Gmail(session).profile(mailbox)
            auth.save(mailbox, credentials)
            print(json.dumps({"authorized": True}))
        elif args.action == "reply":
            from analyst.gmail import outbox
            from analyst.gmail.answers import answer
            from analyst.gmail.replies import deliver

            if not args.send and not args.verify:
                req = outbox.request(path, mailbox, args.run_id)
                content = answer(store, args.run_id, req.question)
                print(
                    json.dumps(
                        {
                            "status": "preview",
                            "to": req.recipient,
                            "body": content.text,
                            "attachments": [name for name, _ in content.attachments],
                        }
                    )
                )
                return 0
            credentials = auth.load(mailbox)
            if not credentials.has_scopes(
                [auth.READ, auth.SEND] if args.send else [auth.READ]
            ):
                raise MailError("gmail.consent_required")
            with AuthorizedSession(credentials, max_refresh_attempts=0) as session:
                result = deliver(
                    store, Gmail(session), address, args.run_id, verify=args.verify
                )
                print(json.dumps(result))
                return int(result["status"] not in {"sent", "verified", "already_sent"})
        else:
            credentials = auth.load(mailbox)
            read = args.action in {"ingest", "process"}
            if read and not credentials.has_scopes([auth.READ]):
                raise MailError("gmail.read_consent_required")
            reply = args.action == "process" and args.reply
            if reply and not credentials.has_scopes([auth.SEND]):
                raise MailError("gmail.send_consent_required")
            with AuthorizedSession(
                credentials, max_refresh_attempts=0 if reply else 2
            ) as session:
                return poll(
                    path,
                    mailbox,
                    Gmail(session),
                    args.watch,
                    store=store if read else None,
                    analysis=settings if args.action == "process" else None,
                    reply=reply,
                )
        return 0
    except KeyboardInterrupt:
        return 130
    except (MailError, StorageError) as exc:
        log.error(str(exc))
    except RefreshError:
        log.error("gmail.auth_required")
    except Exception as exc:
        # OAuth exceptions can contain the callback URL, codes or token response.
        log.error("gmail.failed", extra={"error_type": type(exc).__name__})
    return 1
