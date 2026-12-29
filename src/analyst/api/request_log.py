"""Time HTTP responses through the last body chunk, including SSE and downloads."""

import logging
from time import monotonic

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from analyst.logging_config import elapsed, trace

ACTIONS = {
    "create": "chat.created",
    "upload": "upload.accepted",
    "submit": "chat.submitted",
    "events": "stream.closed",
    "results": "results.returned",
    "report": "report.returned",
    "download": "download.sent",
    "evidence": "evidence.returned",
    "detail": "chat.loaded",
    "search": "history.searched",
    "login": "session.sign_in",
    "logout": "session.signed_out",
}


class RequestLog:
    def __init__(self, app: ASGIApp):
        self.app = app
        self.first_search = True
        self.last_chat = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http" or not scope["path"].startswith(
            ("/api/", "/health")
        ):
            return await self.app(scope, receive, send)
        start = monotonic()
        status = 500
        complete = False

        async def observe(message: Message):
            nonlocal status, complete
            await send(message)
            if message["type"] == "http.response.start":
                status = message["status"]
                if (
                    status == 200
                    and getattr(scope.get("endpoint"), "__name__", None) == "events"
                ):
                    trace("stream.opened", run_id=scope["path_params"]["run"])
            elif message["type"] == "http.response.body" and not message.get(
                "more_body"
            ):
                complete = True

        try:
            await self.app(scope, receive, observe)
        finally:
            action = getattr(scope.get("endpoint"), "__name__", "request")
            params = scope.get("path_params", {})
            state = scope.get("state", {})
            event = ACTIONS.get(action, "api." + action)
            level = logging.INFO
            if state.get("login_rejected"):
                event, level = "session.sign_in_rejected", logging.WARNING
            elif status >= 400 or not complete:
                level = logging.ERROR if status >= 500 else logging.WARNING
                event = "api." + action + ("_rejected" if complete else "_interrupted")
            elif action in {"health", "status", "history", "recent"}:
                level = logging.DEBUG
            elif action == "search":
                level = logging.INFO if self.first_search else logging.DEBUG
                self.first_search = False
            elif action == "detail":
                if self.last_chat == params.get("cid"):
                    level = logging.DEBUG
                self.last_chat = params.get("cid")
            trace(
                event,
                level=level,
                status=status,
                duration_ms=elapsed(start),
                run_id=params.get("run") or state.get("run_id"),
                conversation_id=params.get("cid") or state.get("conversation_id"),
                artifact_id=params.get("artifact"),
                **state.get("log_fields", {}),
            )
