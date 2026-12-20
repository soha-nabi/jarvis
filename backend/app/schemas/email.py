import re
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class EmailMessageSummary(BaseModel):
    id: str
    thread_id: str | None = None
    subject: str = "(No subject)"
    sender: str = ""
    to: str = ""
    snippet: str = ""
    date: str | None = None
    label_ids: list[str] = Field(default_factory=list)
    is_unread: bool = False


class EmailMessageDetail(EmailMessageSummary):
    body_text: str = ""


class EmailThreadResponse(BaseModel):
    thread_id: str
    messages: list[EmailMessageDetail] = Field(default_factory=list)


class EmailLabel(BaseModel):
    id: str
    name: str
    type: str | None = None


class EmailModifyLabelsRequest(BaseModel):
    add_label_ids: list[str] = Field(default_factory=list)
    remove_label_ids: list[str] = Field(default_factory=list)


class EmailSummaryResponse(BaseModel):
    message_id: str
    summary: str
    action_items: list[str] = Field(default_factory=list)
    urgency: Literal["low", "normal", "high"] = "normal"
    untrusted_content_treated_as_data: bool = True


class EmailDraftCreateRequest(BaseModel):
    to_email: str = Field(min_length=3, max_length=320)
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=20000)
    thread_id: str | None = None

    @field_validator("to_email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        stripped = value.strip()
        if not _EMAIL_RE.match(stripped):
            raise ValueError("Invalid email address")
        return stripped

    @field_validator("subject", "body")
    @classmethod
    def validate_non_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field cannot be empty")
        return stripped


class EmailReplyDraftRequest(BaseModel):
    instructions: str = Field(min_length=1, max_length=2000)
    tone: Literal["professional", "concise", "friendly", "firm"] = "professional"

    @field_validator("instructions")
    @classmethod
    def validate_instructions(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Instructions cannot be empty")
        return stripped


class EmailDraftRecord(BaseModel):
    id: UUID
    owner_id: UUID
    external_draft_id: str | None = None
    external_message_id: str | None = None
    to_email: str
    subject: str
    body: str
    status: str
    approval_id: UUID | None = None
    created_at: str | None = None
    updated_at: str | None = None


class ApprovalRequestRecord(BaseModel):
    id: UUID
    owner_id: UUID
    action_type: str
    title: str
    summary: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    status: str
    result: dict[str, Any] | None = None
    error_message: str | None = None
    decided_at: str | None = None
    executed_at: str | None = None


class EmailApprovalDecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]


class EmailSendRequest(BaseModel):
    idempotency_key: str | None = Field(default=None, max_length=128)


class EmailSendResponse(BaseModel):
    ok: bool = True
    draft: EmailDraftRecord
    external_message_id: str
