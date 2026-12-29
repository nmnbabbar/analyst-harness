"""The local HTTP application and lifecycle. Importing this module does no I/O."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from analyst.api import analyses, conversations
from analyst.api.dependencies import ORIGINS
from analyst.api.request_log import RequestLog
from analyst.api.sessions import router as sessions
from analyst.auth import operator_token
from analyst.config import Settings
from analyst.contracts.files import Rejected
from analyst.logging_config import configure_logging, trace
from analyst.services.requests import Conflict, Missing
from analyst.storage.artifacts import ArtifactStore, StorageError
from analyst.workers.runtime import Runtime


def create_app(
    settings: Settings | None = None, *, start_workers: bool = True
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        cfg = settings or Settings()
        configure_logging(cfg.log_level, cfg.log_format)
        trace("server.starting")
        application.state.token = operator_token(cfg)
        runtime = Runtime(
            cfg, ArtifactStore(cfg.data_dir.resolve(), cfg.max_artifact_bytes)
        )
        application.state.runtime = runtime
        if start_workers:
            runtime.start()
        trace("server.ready")
        try:
            yield
        finally:
            await runtime.close()
            trace("server.stopped")

    api = FastAPI(
        title="AnalystHarness",
        version="1.0",
        lifespan=lifespan,
        description="Local attachment analysis. Authorize with the local operator bearer token.",
    )
    api.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["localhost", "127.0.0.1", "[::1]", "testserver"],
    )

    @api.middleware("http")
    async def protect(request: Request, call_next):
        if request.url.path.startswith("/api/"):
            limit = request.app.state.runtime.store.max_bytes + 65536
            length = request.headers.get("content-length")
            if length and (not length.isdecimal() or int(length) > limit):
                return JSONResponse({"detail": "Request too large"}, 413)
            if request.method in ("POST", "PUT", "PATCH") and length is None:
                return JSONResponse({"detail": "Content-Length required"}, 411)
        try:
            response = await call_next(request)
        except Exception as exc:
            response = await error(request, exc)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    api.add_middleware(RequestLog)

    async def error(request: Request, exc: Exception):
        if isinstance(exc, Missing):
            return JSONResponse({"detail": "Not found"}, 404)
        if isinstance(exc, Conflict):
            return JSONResponse({"detail": "Request unavailable in current state"}, 409)
        if isinstance(exc, RequestValidationError):
            return JSONResponse({"detail": "Invalid request fields"}, 422)
        if isinstance(exc, (StorageError, Rejected)):
            return JSONResponse({"detail": str(exc)}, 422)
        logging.getLogger("analyst").error(
            "api.failed", extra={"error_type": type(exc).__name__}
        )
        return JSONResponse({"detail": "Operation failed"}, 500)

    for kind in (
        Missing,
        Conflict,
        RequestValidationError,
        Rejected,
        StorageError,
    ):
        api.add_exception_handler(kind, error)

    @api.get("/health")
    def health():
        return {"status": "ok"}

    @api.get("/")
    def index():
        return {"service": "AnalystHarness API", "status": "running", "docs": "/docs"}

    for router in (conversations.router, analyses.router, sessions):
        api.include_router(router, prefix="/api/v1")
    api.add_middleware(
        CORSMiddleware,
        allow_origins=ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        allow_headers=[
            "Content-Type",
            "Last-Event-ID",
            "X-Analyst-Workspace",
            "Authorization",
        ],
    )
    return api


app = create_app()
