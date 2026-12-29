"""Browser sessions and direct bearer access on the standalone API."""

from analyst.auth import workspace_grant

SEARCH = "/api/v1/conversations/search"
AUTH = "/api/v1/auth"
ORIGIN = "http://127.0.0.1:5173"
HEADERS = {"origin": ORIGIN, "x-analyst-workspace": "1"}


def test_api_only(api):
    assert api.get("/").json()["docs"] == "/docs"
    assert api.get("/session").status_code == 404
    assert api.get("/assets/index.js").status_code == 404
    assert not any(
        "/admin" in path for path in api.get("/openapi.json").json()["paths"]
    )


def test_browser_session(api):
    token = api.app.state.token
    api.headers.clear()
    assert api.get(AUTH + "/me", headers=HEADERS).status_code == 401
    assert api.post(AUTH + "/login", json={"token": token}).status_code == 403
    wrong = api.post(AUTH + "/login", json={"token": "wrong"}, headers=HEADERS)
    assert wrong.status_code == 401 and "set-cookie" not in wrong.headers
    response = api.post(AUTH + "/login", json={"token": token}, headers=HEADERS)
    cookie = response.headers["set-cookie"]
    assert response.status_code == 200 and "Max-Age=604800" in cookie
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and token not in cookie
    assert api.get(AUTH + "/me", headers=HEADERS).json() == {"authenticated": True}
    assert api.post(SEARCH, json={}, headers=HEADERS).status_code == 200
    for headers in (
        {},
        {"origin": ORIGIN},
        dict(HEADERS, origin="http://127.0.0.1:9000"),
    ):
        assert api.post(SEARCH, json={}, headers=headers).status_code == 401
        assert api.post(AUTH + "/logout", headers=headers).status_code == 403
    assert api.post(AUTH + "/logout", headers=HEADERS).status_code == 200
    assert api.post(SEARCH, json={}, headers=HEADERS).status_code == 401


def test_cors_and_bearer(api):
    headers = {
        "Origin": ORIGIN,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type,x-analyst-workspace,last-event-id",
    }
    response = api.options(SEARCH, headers=headers)
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert response.headers["access-control-allow-credentials"] == "true"
    headers["Origin"] = "http://untrusted.example"
    assert api.options(SEARCH, headers=headers).status_code == 400
    assert api.post(SEARCH, json={}).status_code == 200
    grant = workspace_grant(api.app.state.token)
    api.headers["Authorization"] = "Bearer " + grant
    assert api.post(SEARCH, json={}).status_code == 401
    api.headers.clear()
    for bad in (
        grant + "x",
        workspace_grant(api.app.state.token, -1),
        workspace_grant("wrong"),
    ):
        api.cookies.set("analyst_workspace", bad)
        assert api.post(SEARCH, json={}, headers=HEADERS).status_code == 401
