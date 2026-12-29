from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, UploadFile

from analyst.api import schemas
from analyst.api.dependencies import OWNER, Workspace
from analyst.api.schemas import Message, Ticket
from analyst.logging_config import trace
from analyst.services import history as records
from analyst.services import requests

router = APIRouter(prefix="/conversations", tags=["Conversations"])


@router.post("", status_code=201, response_model=schemas.Conversation)
def create(request: Request, app: Workspace):
    request.state.conversation_id = requests.create(app.store.db, OWNER)
    return {"id": request.state.conversation_id, "channel": "web"}


@router.get("", response_model=list[schemas.ConversationSummary])
def history(app: Workspace):
    return records.conversations(app.store.db)


@router.get("/recent", response_model=list[schemas.RecentChat])
def recent(app: Workspace):
    return records.search(app.store.db, channel="web")["items"]


@router.post("/search", response_model=schemas.SearchPage)
def search(app: Workspace, filters: schemas.Search):
    return records.search(app.store.db, **filters.model_dump())


@router.get("/{cid}", response_model=schemas.ConversationDetail)
def detail(app: Workspace, cid: UUID):
    return records.conversation(app.store.db, cid)


@router.post("/{cid}/attachments", status_code=201, response_model=schemas.Upload)
def upload(request: Request, app: Workspace, cid: UUID, file: UploadFile):
    trace("upload.validating", conversation_id=cid)
    item = requests.upload(
        app.store,
        str(cid),
        OWNER,
        file.filename or "",
        file.content_type or "application/octet-stream",
        file.file.read(app.store.max_bytes + 1),
    )
    request.state.log_fields = {"kind": item["kind"], "bytes": item["size_bytes"]}
    return item


@router.get(
    "/{cid}/attachments",
    response_model=list[schemas.Attachment],
    response_model_exclude_unset=True,
)
def attachments(app: Workspace, cid: UUID):
    return records.attachments(app.store.db, cid)


@router.post("/{cid}/messages", status_code=202)
def submit(request: Request, app: Workspace, cid: UUID, message: Message) -> Ticket:
    trace(
        "chat.answer"
        if message.answer_to
        else "chat.follow_up"
        if message.parent_run_id
        else "chat.question",
        conversation_id=cid,
        run_id=message.answer_to,
        parent_run_id=message.parent_run_id,
    )
    if (
        not app.settings.model_configured
        and not message.answer_to
        and not requests.local_request(
            message.text, message.attachment_ids, message.parent_run_id
        )
    ):
        raise HTTPException(503, "Gemini is not configured")
    if message.answer_to:
        run = str(message.answer_to)
        requests.resume(
            app.store.db,
            str(cid),
            run,
            message.text,
            web_only=True,
            local_only=not app.settings.model_configured,
        )
    else:
        run = requests.submit(
            app.store,
            str(cid),
            OWNER,
            message.text,
            message.attachment_ids,
            parent_run_id=message.parent_run_id,
            rule=message.check,
            allow_code=message.allow_code,
        )
    request.state.run_id = run
    return Ticket(conversation_id=cid, run_id=UUID(run))
