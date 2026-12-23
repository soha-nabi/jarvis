from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

KippsStage = Literal[
    "new",
    "onboarded",
    "active",
    "follow_up_due",
    "needs_attention",
    "completed",
    "inactive",
]
KippsChannel = Literal["whatsapp", "voice_fallback"]
FollowUpTemplateName = Literal[
    "jarvis_commitment_reminder",
    "jarvis_completion_check",
    "jarvis_daily_agenda",
]
TemplateApprovalStatus = Literal["pending_meta_approval", "approved", "rejected"]


class KippsInboundWebhookRequest(BaseModel):
    phone: str | None = None
    sender_phone: str | None = None
    whatsapp_number: str | None = None
    from_number: str | None = Field(default=None, alias="from")
    message: str | None = None
    text: str | None = None
    transcript: str | None = None
    profile_name: str | None = None
    name: str | None = None
    channel: Literal["whatsapp", "voice"] = "whatsapp"
    image_url: str | None = None
    event_id: str | None = None

    model_config = {"populate_by_name": True}

    def resolved_phone(self) -> str:
        return (
            self.phone
            or self.sender_phone
            or self.whatsapp_number
            or self.from_number
            or ""
        ).strip()

    def resolved_message(self) -> str:
        return (self.message or self.text or self.transcript or "").strip()

    def resolved_name(self) -> str:
        return (self.profile_name or self.name or "").strip()


class KippsPublicSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=500)

    @field_validator("query")
    @classmethod
    def validate_query(cls, value: str) -> str:
        query = value.strip()
        if not query:
            raise ValueError("Query cannot be blank")
        return query


class KippsPublicSearchResult(BaseModel):
    title: str
    description: str
    source_url: str


class KippsPublicSearchResponse(BaseModel):
    results: list[KippsPublicSearchResult]


class KippsInboundWebhookResponse(BaseModel):
    ok: bool
    linked: bool = False
    approval_decided: bool = False
    channel: Literal["whatsapp", "voice"] = "whatsapp"
    reply: str
    session_id: UUID | None = None
    execution_id: UUID | None = None


class KippsCrmSyncRequest(BaseModel):
    phone: str | None = None
    first_name: str | None = Field(default=None, max_length=120)
    last_name: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=255)
    stage: KippsStage = "active"
    tags: list[str] = Field(default_factory=lambda: ["jarvis_user"])
    custom_fields: dict[str, Any] = Field(default_factory=dict)
    channel: KippsChannel = "whatsapp"
    template_name: FollowUpTemplateName | None = None


class KippsCrmSyncResponse(BaseModel):
    ok: bool
    configured: bool
    sync_status: Literal["pending", "synced", "failed", "unconfigured"]
    stage: KippsStage
    tags: list[str] = Field(default_factory=list)
    channel: KippsChannel = "whatsapp"
    error: str | None = None


class WhatsAppLinkResponse(BaseModel):
    ok: bool = True
    status: str
    phone_e164: str | None = None
    verification_code: str | None = None
    code_expires_at: str | None = None
    instructions: str | None = None


class FollowUpScheduleRequest(BaseModel):
    commitment_id: UUID | None = None
    template_name: FollowUpTemplateName
    channel: KippsChannel = "whatsapp"
    scheduled_for: datetime
    template_approval_status: TemplateApprovalStatus = "pending_meta_approval"
    timezone: str = "Asia/Kolkata"
    payload: dict[str, Any] = Field(default_factory=dict)


class ScheduledFollowupRecord(BaseModel):
    id: UUID
    owner_id: UUID
    commitment_id: UUID | None = None
    template_name: str
    template_approval_status: str = "pending_meta_approval"
    channel: str = "whatsapp"
    scheduled_for: str
    payload: dict[str, Any] = Field(default_factory=dict)
    status: str
    attempts: int = 0
    last_error: str | None = None
    sent_at: str | None = None


class AutomationRunRequest(BaseModel):
    action: Literal["reminders", "overdue_checks", "daily_agenda", "all"] = "all"
    timezone: str = "Asia/Kolkata"
    dry_run: bool = False


class AutomationRunResponse(BaseModel):
    ok: bool = True
    action: str
    checked: int = 0
    sent: int = 0
    awaiting_template_approval: int = 0
    awaiting_webhook_config: int = 0
    overdue_reschedule_suggestions: int = 0
    failed: int = 0
    details: list[dict[str, Any]] = Field(default_factory=list)
