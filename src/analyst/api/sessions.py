"""JSON endpoints for the separate React client."""

import secrets

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, SecretStr

from analyst.api.dependencies import COOKIE, Workspace, browser_request
from analyst.auth import SESSION_SECONDS, workspace_grant

router = APIRouter(prefix="/auth", tags=["Authentication"])


class Login(BaseModel):
    token: SecretStr


@router.post("/login")
def login(request: Request, response: Response, body: Login):
    if not browser_request(request):
        raise HTTPException(403, "Use the local frontend to sign in")
    key = request.app.state.token
    if not secrets.compare_digest(
        body.token.get_secret_value().strip().encode(), key.encode()
    ):
        request.state.login_rejected = True
        raise HTTPException(401, "Invalid operator token")
    response.set_cookie(
        COOKIE,
        workspace_grant(key),
        max_age=SESSION_SECONDS,
        path="/api/v1",
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )
    return {"authenticated": True}


@router.get("/me")
def me(app: Workspace):
    return {"authenticated": True}


@router.post("/logout")
def logout(request: Request, response: Response):
    if not browser_request(request):
        raise HTTPException(403, "Use the local frontend to sign out")
    response.delete_cookie(COOKIE, path="/api/v1", httponly=True, samesite="strict")
    return {"authenticated": False}
