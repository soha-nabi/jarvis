from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

from app.schemas.email import ApprovalRequestRecord

AgentIntentType = Literal[
    "task",
    "calendar",
    "email",
    "web",
    "memory",
    "daily_agenda",
    "multi_intent",
    "clarification",
    "general",
]

ExecutionStatus = Literal[
    "completed",
    "partial_failure",
    "awaiting_clarification",
    "awaiting_approval",
    "failed",
]

StepOutcomeStatus = Literal[
    "succeeded",
    "failed",
    "pending_approval",
    "conflict_detected",
    "skipped",
]


class AgentMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    session_id: UUID | None = None
    timezone: str = "Asia/Kolkata"
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Message cannot be empty")
        return stripped

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        cleaned = value.strip() or "Asia/Kolkata"
        try:
            ZoneInfo(cleaned)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Invalid IANA timezone: {cleaned}") from exc
        return cleaned


class ToolCallPlan(BaseModel):
    step_index: int
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    rationale: str = ""


class ExecutionPlan(BaseModel):
    intents: list[AgentIntentType] = Field(default_factory=list)
    needs_clarification: bool = False
    clarifying_question: str | None = None
    steps: list[ToolCallPlan] = Field(default_factory=list)


class ToolExecutionResult(BaseModel):
    step_index: int
    tool_name: str
    status: StepOutcomeStatus
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    approval_id: UUID | None = None
    error: str | None = None


class AgentExecutionTrace(BaseModel):
    correlation_id: str
    session_id: UUID
    execution_id: UUID
    memory_hits_used: int
    steps_planned: int
    steps_executed: int
    duration_ms: float
    step_statuses: list[str] = Field(default_factory=list)


class AgentSessionMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    timestamp: str
    outcomes: list[ToolExecutionResult] = Field(default_factory=list)


class AgentExecutionRecord(BaseModel):
    execution_id: UUID
    session_id: UUID
    owner_id: UUID
    status: ExecutionStatus
    plan: ExecutionPlan
    outcomes: list[ToolExecutionResult] = Field(default_factory=list)
    pending_approval_ids: list[UUID] = Field(default_factory=list)
    reply: str
    created_at: str


class AgentSessionRecord(BaseModel):
    session_id: UUID
    owner_id: UUID
    title: str = "New conversation"
    timezone: str = "Asia/Kolkata"
    messages: list[AgentSessionMessage] = Field(default_factory=list)
    last_execution_id: UUID | None = None
    created_at: str
    updated_at: str


class AgentSessionRenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        title = " ".join(value.split())
        if not title:
            raise ValueError("Title cannot be blank")
        return title


class AgentMessageResponse(BaseModel):
    session_id: UUID
    execution_id: UUID
    status: ExecutionStatus
    reply: str
    needs_clarification: bool = False
    clarifying_question: str | None = None
    plan: ExecutionPlan
    outcomes: list[ToolExecutionResult] = Field(default_factory=list)
    pending_approvals: list[ApprovalRequestRecord] = Field(default_factory=list)
    trace: AgentExecutionTrace


class AgentApprovalActionRequest(BaseModel):
    decision: Literal["approve", "reject"]
