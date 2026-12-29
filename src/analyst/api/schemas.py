from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from analyst.checks.policy import Rule
from analyst.graph.state import MAX_FILES


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Message(Input):
    text: str = Field(min_length=1, max_length=2000)
    attachment_ids: list[UUID] = Field(default_factory=list, max_length=MAX_FILES)
    answer_to: UUID | None = None
    parent_run_id: UUID | None = None
    check: Rule | None = None
    allow_code: bool = False

    @model_validator(mode="after")
    def scope(self):
        if self.answer_to is not None:
            if (
                self.parent_run_id
                or self.attachment_ids
                or self.check
                or self.allow_code
            ):
                raise ValueError(
                    "An answer cannot change the original inputs or permissions"
                )
        elif not self.attachment_ids and not self.parent_run_id:
            raise ValueError("Attach at least one file")
        return self


class Ticket(BaseModel):
    conversation_id: UUID
    run_id: UUID
    status: Literal["queued"] = "queued"


Channel = Literal["web", "gmail"]
RunState = Literal[
    "pending",
    "staged",
    "queued",
    "running",
    "waiting",
    "completed",
    "failed",
    "cancelled",
    "interrupted",
]


class Conversation(BaseModel):
    id: UUID
    channel: Channel


class ConversationSummary(Conversation):
    created_at: str


class RecentChat(BaseModel):
    id: UUID
    title: str


class Search(Input):
    text: str = Field(default="", max_length=2000)
    channel: Channel | None = None
    before: int | None = Field(default=None, gt=0, le=2**63 - 1)


class SearchHit(RecentChat):
    channel: Channel
    updated_at: str
    match_id: int
    snippet: str


class SearchPage(BaseModel):
    items: list[SearchHit]
    before: int | None


class SavedMessage(BaseModel):
    id: int
    run_id: UUID
    role: Literal[
        "request", "clarification", "answer", "version_question", "version_answer"
    ]
    content: str
    created_at: str
    state: RunState
    input_version: int | None
    parent_run_id: UUID | None


class SnapshotFile(BaseModel):
    kind: Literal["csv", "xlsx"]
    size_bytes: int


class InputVersion(BaseModel):
    version: int
    run_id: UUID
    created_at: str
    files: list[SnapshotFile]


class ConversationDetail(ConversationSummary):
    messages: list[SavedMessage]
    versions: list[InputVersion]


class Upload(BaseModel):
    id: UUID
    kind: Literal["csv", "xlsx"]
    size_bytes: int


class Attachment(Upload):
    created_at: str
    run_id: UUID | None = None
    input_version: int | None = None


class RunSummary(BaseModel):
    run_id: UUID
    conversation_id: UUID | None
    input_version: int | None
    parent_run_id: UUID | None
    status: RunState
    created_at: str


class RunStatus(RunSummary):
    error: str | None


class Output(BaseModel):
    name: str
    tool: str
    type: str
    candidate: bool
    artifact_id: UUID
    attempt_id: UUID
    columns: list[str]
    check_id: UUID | None = None
    preview: list[dict] | None = None
    rows: int | None = None


class CheckEvidence(BaseModel):
    run_id: UUID
    check_id: UUID
    attempt_id: UUID
    source_id: UUID
    candidate_id: UUID
    approved_id: UUID | None
    verdict: Literal["pass", "reject", "inconclusive"]
    reason: str | None
    rule: Rule
    version: int
    created_at: str
    facts: dict | None = None
    summary: dict | None = None


class Results(BaseModel):
    run_id: UUID
    status: Literal["waiting", "completed", "failed"]
    model_calls: int
    repaired: bool
    plans: list[dict]
    outputs: list[Output]
    rule: Rule | None = None
    checks: list[CheckEvidence] | None = None
    question: str | None = None
    error: str | None = None
