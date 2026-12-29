import asyncio
import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Request, Response
from fastapi.responses import HTMLResponse, StreamingResponse

from analyst.api import schemas
from analyst.api.dependencies import Workspace
from analyst.reporting.render import render
from analyst.services import analysis, trace_view
from analyst.services import history as records

router = APIRouter(tags=["Analyses"])


@router.get("/analyses", response_model=list[schemas.RunSummary])
def history(app: Workspace):
    return records.analyses(app.store.db)


@router.get("/analyses/{run}", response_model=schemas.RunStatus)
def status(app: Workspace, run: UUID):
    return analysis.status(app.store, str(run))


@router.get("/analyses/{run}/trace")
def trace_details(app: Workspace, run: UUID):
    return trace_view.overview(app.store, run)


@router.get("/analyses/{run}/trace/scripts/{attempt}")
def trace_script(app: Workspace, run: UUID, attempt: UUID):
    return trace_view.source(app.store, run, attempt)


@router.get(
    "/analyses/{run}/results",
    response_model=schemas.Results,
    response_model_exclude_unset=True,
)
def results(app: Workspace, run: UUID):
    return analysis.saved(app.store, run)


@router.get(
    "/analyses/{run}/evidence",
    response_model=list[schemas.CheckEvidence],
    response_model_exclude_unset=True,
)
def evidence(app: Workspace, run: UUID):
    return analysis.saved(app.store, run).get("checks", [])


@router.get("/analyses/{run}/report", response_class=HTMLResponse)
def report(app: Workspace, run: UUID):
    return HTMLResponse(
        render(analysis.saved(app.store, run)),
        headers={
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:"
        },
    )


@router.get(
    "/analyses/{run}/events",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}}},
)
async def events(
    app: Workspace, run: UUID, last_event_id: Annotated[int, Header(ge=0)] = 0
):
    """Replay durable SSE progress from Last-Event-ID, then follow the active job."""
    path = app.store.db
    await asyncio.to_thread(analysis.status, app.store, str(run))

    async def stream():
        cursor = last_event_id
        while not app.stop.is_set():
            state, rows = await asyncio.to_thread(
                analysis.progress, path, str(run), cursor
            )
            for row in rows:
                cursor = row["id"]
                yield f"id: {cursor}\nevent: {row['event']}\ndata: {json.dumps(dict(row))}\n\n"
            if not state or state[0] not in ("queued", "running"):
                return
            await asyncio.sleep(0.25)

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
    )


@router.get(
    "/artifacts/{artifact}/download",
    response_class=Response,
    responses={
        200: {
            "content": {
                "application/octet-stream": {
                    "schema": {"type": "string", "format": "binary"}
                }
            }
        }
    },
)
def download(request: Request, app: Workspace, artifact: UUID):
    record, data = analysis.download(app.store, artifact)
    request.state.run_id = record.run_id
    request.state.log_fields = {"kind": record.file_type, "bytes": len(data)}
    mime = {
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "png": "image/png",
    }
    return Response(
        data,
        media_type=mime.get(record.file_type, "application/octet-stream"),
        headers={
            "Content-Disposition": f'attachment; filename="{artifact}.{record.file_type}"'
        },
    )
