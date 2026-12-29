# Run the web workspace

27 December 2026 · [Startup commands](../README.md#start-the-web-app) · [Service design](19-architecture.md)

Run FastAPI and Vite in separate terminals. Use [127.0.0.1:5173](http://127.0.0.1:5173/) for React. [127.0.0.1:8000](http://127.0.0.1:8000/) returns service metadata. The API does not serve a frontend build. Use `npm.cmd --prefix frontend run build` and `npm.cmd --prefix frontend run preview` to test the compiled UI after stopping the development UI.

## How access works

1. [React](../frontend/src/Session.tsx) checks `GET /api/v1/auth/me`. If FastAPI is offline, start it and select **Retry connection**. If the session has expired, enter the local operator token. The default file is `%LOCALAPPDATA%\AnalystHarness\api-token`. An explicit `ANALYST_API_TOKEN` overrides that file.
2. The form sends the token to `POST /api/v1/auth/login`. The [API](../src/analyst/api/sessions.py) sets a signed, HTTP-only, SameSite Strict cookie for seven days. React clears the input and keeps the credential out of local and session storage.
3. The [client](../frontend/src/api.ts) sends credentialed requests directly to FastAPI. Browser sessions require an allowed origin and the workspace header. Use `127.0.0.1` for both processes. Mixing `localhost` and `127.0.0.1` prevents the browser from sharing a strict cookie. The API allows the local frontend on port 5173.
4. **Sign out** calls `POST /api/v1/auth/logout`, clears the cookie and removes cached queries. To invalidate outstanding signed sessions, rotate the operator token and restart FastAPI.

Swagger and other direct clients use a bearer token. Both authentication methods allow read-only access to Gmail history. The [Gmail CLI](19-architecture.md#gmail-commands) owns mailbox management. Keep the services bound to loopback on a trusted computer.

## Terminal logs

The FastAPI and Gmail terminals show their own worker events. The short chat ID ties uploads to a question. The queue entry connects that chat to a run ID. Follow that run through the worker, model calls, tools, checks, live progress stream and result requests. A clarification keeps the run ID. A follow-up creates a new run and references its parent.

Example excerpts from a successful run might look like this.

~~~text
17:47:40.371  INFO     ANALYSIS   Queued       | run d47d2d14 | chat 3ecbe911
17:47:41.820  INFO     MODEL      Response     | run d47d2d14 | call 1 | plan | 1.02 s
17:47:41.989  INFO     EXECUTE    Started      | run d47d2d14 | step 1 | aggregate
17:47:42.187  INFO     ANALYSIS   Completed    | run d47d2d14 | outputs 1 | 1.78 s
17:47:42.377  INFO     RESULTS    Returned     | run d47d2d14 | HTTP 200 | 15 ms
~~~

Terminal timestamps use local time. Durations refer to the named operation. Analysis duration covers one worker turn, excluding time spent waiting for an answer. Stream duration includes the time the browser stayed connected. A completed run can still have a held candidate. Look for a passed check when independent verification was requested.

Use `ANALYST_LOG_LEVEL=INFO` for normal use. `DEBUG` includes repeated history reads, preparation, sandbox staging and file verification. `WARNING` and `ERROR` reduce the output. Set `ANALYST_LOG_FORMAT=json` for structured application events with UTC timestamps and full IDs. The default is `terminal`. Restart after editing `.env`.

The application timeline excludes question text, filenames, data rows, credentials and raw exception messages. It does not create a log file. When running Uvicorn separately, add `--no-access-log` to suppress its additional request lines.

## Troubleshooting

- **Missing dependencies** — Run `uv sync --locked` and `npm.cmd --prefix frontend ci` at the repository root.
- **Backend unavailable** — Check [health](http://127.0.0.1:8000/health) and `VITE_API_BASE_URL`. Restart Vite after editing its environment.
- **Sign-in fails** — Check the API host, the token override and the frontend origin. The Gemini key cannot sign in to the application.
- **Model unavailable** — Check `GEMINI_API_KEY` in the root `.env` and restart the affected Python process. [Supported local requests](18-errors.md) work without a model key.

See the [session tests](../tests/test_sessions.py) and [React tests](../frontend/src/session.test.tsx).
