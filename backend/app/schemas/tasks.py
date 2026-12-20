from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

CommitmentStatus = Literal["planned", "in_progress", "completed", "snoozed"]
CommitmentPriority = Literal["low", "normal", "high"]
CommitmentSource = Literal["manual", "whatsapp", "voice", "screenshot", "calendar", "jarvis"]
FollowUpTemplate = Literal[
    "jarvis_commitment_reminder",
    "jarvis_completion_check",
    "jarvis_daily_agenda",
]
FollowUpChannel = Literal["whatsapp", "voice_fallback"]


class TaskFollowUpCreate(BaseModel):
    """Optional follow-up metadata attached when creating or updating a task."""

    template_name: FollowUpTemplate = "jarvis_commitment_reminder"
    channel: FollowUpChannel = "whatsapp"
    scheduled_for: datetime
    payload: dict[str, Any] = Field(default_factory=dict)


class TaskFollowUpMetadata(BaseModel):
    """Follow-up metadata persisted in public.scheduled_followups."""

    id: UUID
    commitment_id: UUID | None = None
    template_name: str
    channel: str
    scheduled_for: str
    status: str
    payload: dict[str, Any] = Field(default_factory=dict)


class TaskCreateRequest(BaseModel):
    """Validated payload for creating a personal commitment/task."""

    title: str = Field(min_length=1, max_length=300)
    details: str | None = Field(default=None, max_length=4000)
    status: CommitmentStatus = "planned"
    priority: CommitmentPriority = "normal"
    due_at: datetime | None = None
    source: CommitmentSource = "manual"
    follow_up: TaskFollowUpCreate | None = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Task title cannot be empty")
        return stripped

    @field_validator("details")
    @classmethod
    def normalize_details(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class TaskUpdateRequest(BaseModel):
    """Validated payload for updating a personal commitment/task."""

    title: str | None = Field(default=None, min_length=1, max_length=300)
    details: str | None = Field(default=None, max_length=4000)
    status: CommitmentStatus | None = None
    priority: CommitmentPriority | None = None
    due_at: datetime | None = None
    completed_at: datetime | None = None
    follow_up: TaskFollowUpCreate | None = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Task title cannot be empty")
        return stripped

    @field_validator("details")
    @classmethod
    def normalize_details(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "TaskUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided to update a task")
        return self


class TaskCompleteRequest(BaseModel):
    """Optional payload when marking a task as completed."""

    completed_at: datetime | None = None
