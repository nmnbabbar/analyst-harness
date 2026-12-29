"""One local operator, authenticated by bearer token or browser session."""

import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from analyst.auth import valid_grant
from analyst.workers.runtime import Runtime

OWNER = "local"
COOKIE = "analyst_workspace"
ORIGINS = ["http://127.0.0.1:5173", "http://localhost:5173"]
bearer = HTTPBearer(auto_error=False)


def browser_request(request: Request) -> bool:
    return (
        request.headers.get("origin") in ORIGINS
        and request.headers.get("x-analyst-workspace") == "1"
    )


def runtime(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
) -> Runtime:
    key = request.app.state.token
    if credentials:
        valid = secrets.compare_digest(credentials.credentials.encode(), key.encode())
    else:
        valid = browser_request(request) and valid_grant(
            key, request.cookies.get(COOKIE, "")
        )
    if not valid:
        raise HTTPException(
            401,
            "Sign in or supply an operator token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return request.app.state.runtime


Workspace = Annotated[Runtime, Depends(runtime)]
