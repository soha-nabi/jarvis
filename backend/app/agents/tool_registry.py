from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from app.core.exceptions import BadRequestError
from app.core.security import AuthenticatedUser
from app.schemas.calendar import (
    AvailabilityCheckRequest,
    CalendarEventCreateRequest,
    CalendarRescheduleRequest,
)
from app.schemas.email import (
    EmailDraftCreateRequest,
    EmailReplyDraftRequest,
    EmailSendRequest,
)
from app.schemas.memory import MemoryContextRequest, MemoryCreateRequest
from app.schemas.tasks import CommitmentPriority, CommitmentStatus, TaskCreateRequest
from app.schemas.web_intelligence import (
    OpportunityDiscoverRequest,
    OpportunityType,
    WebSearchRequest,
)
from app.services.calendar_service import CalendarService
from app.services.email_service import EmailService
from app.services.memory_service import MemoryService
from app.services.task_service import TaskService
from app.services.web_intelligence_service import WebIntelligenceService


@dataclass
class ToolContext:
    user: AuthenticatedUser
    user_jwt: str
    timezone: str = "Asia/Kolkata"


@dataclass
class ToolExecutionOutcome:
    status: str
    summary: str
    data: dict[str, Any]
    approval_id: UUID | None = None


@dataclass(frozen=True)
class RegisteredTool:
    name: str
    engine: str
    description: str
    args_schema: type[BaseModel]
    side_effecting: bool
    handler: Callable[[BaseModel, ToolContext], Awaitable[ToolExecutionOutcome]]


# --- Tool Argument Schemas ---


class TaskListArgs(BaseModel):
    status: CommitmentStatus | None = None
    priority: CommitmentPriority | None = None


class TaskIdArgs(BaseModel):
    task_id: UUID


class CalendarListArgs(BaseModel):
    include_cancelled: bool = False


class CalendarEventIdArgs(BaseModel):
    event_id: UUID


class CalendarRescheduleArgs(BaseModel):
    event_id: UUID
    start_at: datetime
    end_at: datetime
    timezone: str = "Asia/Kolkata"


class EmailListArgs(BaseModel):
    q: str | None = None
    unread_only: bool = False
    max_results: int = Field(default=10, ge=1, le=25)


class EmailMessageIdArgs(BaseModel):
    message_id: str = Field(min_length=1, max_length=200)


class EmailReplyArgs(BaseModel):
    message_id: str = Field(min_length=1, max_length=200)
    instructions: str = Field(min_length=1, max_length=2000)
    tone: str = "professional"


class EmailSendDraftArgs(BaseModel):
    draft_id: UUID
    idempotency_key: str | None = None


class DailyAgendaArgs(BaseModel):
    date: str | None = None


class WebDiscoverArgs(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    opportunity_type: OpportunityType = "general"
    # Saving by default: when the user asks the chat to find something, the
    # results should be in Opportunity Intelligence afterwards, not only in the
    # reply text.
    save: bool = True


class ToolRegistry:
    """Registry of typed, Pydantic-validated tools backed by JARVIS's 5 engines."""

    def __init__(self) -> None:
        self._tools: dict[str, RegisteredTool] = {}

    def register(self, tool: RegisteredTool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> RegisteredTool:
        tool = self._tools.get(name)
        if tool is None:
            raise BadRequestError(f"Unknown or disallowed tool: {name}")
        return tool

    def list_catalog(self) -> list[dict[str, Any]]:
        return [
            {
                "name": t.name,
                "engine": t.engine,
                "description": t.description,
                "parameters": t.args_schema.model_json_schema().get("properties", {}),
                "required": t.args_schema.model_json_schema().get("required", []),
            }
            for t in self._tools.values()
        ]


def build_tool_registry(
    *,
    task_service: TaskService,
    calendar_service: CalendarService,
    email_service: EmailService,
    web_service: WebIntelligenceService,
    memory_service: MemoryService,
) -> ToolRegistry:
    registry = ToolRegistry()

    async def _task_create(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        req = TaskCreateRequest.model_validate(args.model_dump())
        rec = await task_service.create_task(req, ctx.user, ctx.user_jwt)
        due = ""
        if rec.due_at:
            due = f", due {str(rec.due_at)[:16].replace('T', ' ')}"
        return ToolExecutionOutcome(
            status="succeeded",
            summary=f"Created commitment '{rec.title}' ({rec.priority}{due}).",
            data={"task": rec.model_dump(mode="json")},
        )

    async def _task_list(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        assert isinstance(args, TaskListArgs)
        items = await task_service.list_tasks(
            ctx.user, ctx.user_jwt, status=args.status, priority=args.priority
        )
        return ToolExecutionOutcome(
            status="succeeded",
            summary=f"Retrieved {len(items)} commitment(s).",
            data={"count": len(items), "tasks": [i.model_dump(mode="json") for i in items]},
        )

    async def _task_complete(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        assert isinstance(args, TaskIdArgs)
        rec = await task_service.complete_task(args.task_id, ctx.user, ctx.user_jwt)
        return ToolExecutionOutcome(
            status="succeeded",
            summary=f"Marked commitment '{rec.title}' as completed.",
            data={"task": rec.model_dump(mode="json")},
        )

    async def _task_delete(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        assert isinstance(args, TaskIdArgs)
        await task_service.delete_task(args.task_id, ctx.user, ctx.user_jwt)
        return ToolExecutionOutcome(
            status="succeeded",
            summary=f"Deleted commitment {args.task_id}.",
            data={"deleted_task_id": str(args.task_id)},
        )

    async def _cal_list(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        assert isinstance(args, CalendarListArgs)
        events = await calendar_service.list_events(
            ctx.user, ctx.user_jwt, include_cancelled=args.include_cancelled
        )
        return ToolExecutionOutcome(
            status="succeeded",
            summary=f"Retrieved {len(events)} calendar event(s).",
            data={"count": len(events), "events": [e.model_dump(mode="json") for e in events]},
        )

    async def _cal_availability(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        req = AvailabilityCheckRequest.model_validate(args.model_dump())
        res = await calendar_service.check_availability(req, ctx.user, ctx.user_jwt)
        summary = (
            "Requested time slot is available."
            if res.available
            else f"Conflict detected with {len(res.conflicts)} event(s); "
            f"{len(res.suggested_slots)} alternative slot(s) suggested."
        )
        return ToolExecutionOutcome(
            status="succeeded" if res.available else "conflict_detected",
            summary=summary,
            data=res.model_dump(mode="json"),
        )

    async def _cal_create(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        req = CalendarEventCreateRequest.model_validate(args.model_dump())
        avail = await calendar_service.check_availability(
            AvailabilityCheckRequest(
                start_at=req.start_at, end_at=req.end_at, timezone=req.timezone
            ),
            ctx.user,
            ctx.user_jwt,
        )
        if avail.has_conflict:
            return ToolExecutionOutcome(
                status="conflict_detected",
                summary=(
                    f"Cannot schedule '{req.title}' without resolving "
                    f"{len(avail.conflicts)} conflict(s)."
                ),
                data={
                    "conflicts": [c.model_dump(mode="json") for c in avail.conflicts],
                    "suggested_slots": [s.model_dump(mode="json") for s in avail.suggested_slots],
                },
            )
        rec = await calendar_service.create_event(req, ctx.user, ctx.user_jwt)
        return ToolExecutionOutcome(
            status="succeeded",
            summary=f"Scheduled '{rec.title}' ({rec.start_at}).",
            data={"event": rec.model_dump(mode="json")},
        )

    async def _cal_reschedule(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        assert isinstance(args, CalendarRescheduleArgs)
        avail = await calendar_service.check_availability(
            AvailabilityCheckRequest(
                start_at=args.start_at, end_at=args.end_at, timezone=args.timezone
            ),
            ctx.user,
            ctx.user_jwt,
        )
        if avail.has_conflict:
            return ToolExecutionOutcome(
                status="conflict_detected",
                summary="New time slot has scheduling conflicts.",
                data={
                    "conflicts": [c.model_dump(mode="json") for c in avail.conflicts],
                    "suggested_slots": [s.model_dump(mode="json") for s in avail.suggested_slots],
                },
            )
        rec = await calendar_service.reschedule_event(
            args.event_id,
            CalendarRescheduleRequest(
                start_at=args.start_at, end_at=args.end_at, timezone=args.timezone
            ),
            ctx.user,
            ctx.user_jwt,
        )
        return ToolExecutionOutcome(
            status="succeeded",
            summary=f"Rescheduled '{rec.title}' to {rec.start_at}.",
            data={"event": rec.model_dump(mode="json")},
        )

    async def _cal_delete(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        assert isinstance(args, CalendarEventIdArgs)
        await calendar_service.delete_event(args.event_id, ctx.user, ctx.user_jwt)
        return ToolExecutionOutcome(
            status="succeeded",
            summary=f"Deleted calendar event {args.event_id}.",
            data={"deleted_event_id": str(args.event_id)},
        )

    async def _email_list(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        assert isinstance(args, EmailListArgs)
        msgs = await email_service.list_messages(
            ctx.user, q=args.q, unread_only=args.unread_only, max_results=args.max_results
        )
        return ToolExecutionOutcome(
            status="succeeded",
            summary=f"Retrieved {len(msgs)} email message(s).",
            data={"count": len(msgs), "messages": [m.model_dump(mode="json") for m in msgs]},
        )

    async def _email_summarize(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        assert isinstance(args, EmailMessageIdArgs)
        res = await email_service.summarize_message(ctx.user, args.message_id)
        return ToolExecutionOutcome(
            status="succeeded",
            summary=f"Summarized email {args.message_id} (urgency: {res.urgency}).",
            data=res.model_dump(mode="json"),
        )

    async def _email_create_draft(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        req = EmailDraftCreateRequest.model_validate(args.model_dump())
        draft = await email_service.create_draft(req, ctx.user, ctx.user_jwt)
        return ToolExecutionOutcome(
            status="pending_approval",
            summary=f"Created email draft to {draft.to_email} awaiting your explicit approval.",
            data={"draft": draft.model_dump(mode="json")},
            approval_id=draft.approval_id,
        )

    async def _email_reply_draft(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        assert isinstance(args, EmailReplyArgs)
        tone = (
            args.tone
            if args.tone in ("professional", "concise", "friendly", "firm")
            else "professional"
        )
        draft = await email_service.generate_reply_draft(
            args.message_id,
            EmailReplyDraftRequest(instructions=args.instructions, tone=tone),  # type: ignore[arg-type]
            ctx.user,
            ctx.user_jwt,
        )
        return ToolExecutionOutcome(
            status="pending_approval",
            summary=f"Created reply draft to {draft.to_email} awaiting your explicit approval.",
            data={"draft": draft.model_dump(mode="json")},
            approval_id=draft.approval_id,
        )

    async def _email_send(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        assert isinstance(args, EmailSendDraftArgs)
        res = await email_service.send_approved_draft(
            args.draft_id,
            EmailSendRequest(idempotency_key=args.idempotency_key),
            ctx.user,
            ctx.user_jwt,
        )
        return ToolExecutionOutcome(
            status="succeeded",
            summary=f"Sent approved email {res.external_message_id}.",
            data=res.model_dump(mode="json"),
        )

    async def _web_search(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        req = WebSearchRequest.model_validate(args.model_dump())
        res = await web_service.search(req)
        return ToolExecutionOutcome(
            status="succeeded",
            summary=f"Found {len(res.results)} web result(s) via {res.provider_used}.",
            data=res.model_dump(mode="json"),
        )

    async def _web_discover(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        assert isinstance(args, WebDiscoverArgs)
        res = await web_service.discover_opportunities(
            OpportunityDiscoverRequest(
                query=args.query, opportunity_type=args.opportunity_type, save=args.save
            ),
            ctx.user,
            ctx.user_jwt,
        )
        return ToolExecutionOutcome(
            status="succeeded",
            summary=f"Discovered {len(res.opportunities)} opportunity lead(s).",
            data=res.model_dump(mode="json"),
        )

    async def _memory_create(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        req = MemoryCreateRequest.model_validate(args.model_dump())
        rec = await memory_service.create_memory(req, ctx.user, ctx.user_jwt)
        return ToolExecutionOutcome(
            status="succeeded",
            summary=f"Saved memory '{rec.title}'.",
            data={"memory": rec.model_dump(mode="json")},
        )

    async def _memory_search(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        req = MemoryContextRequest.model_validate(args.model_dump())
        res = await memory_service.retrieve_context(req, ctx.user, ctx.user_jwt)
        return ToolExecutionOutcome(
            status="succeeded",
            summary=f"Retrieved {len(res.memories)} relevant memory item(s).",
            data=res.model_dump(mode="json"),
        )

    async def _agenda_daily(args: BaseModel, ctx: ToolContext) -> ToolExecutionOutcome:
        assert isinstance(args, DailyAgendaArgs)
        tz = ZoneInfo(ctx.timezone)
        now_local = datetime.now(UTC).astimezone(tz)
        target = now_local.date()
        if args.date:
            try:
                target = datetime.fromisoformat(args.date).date()
            except ValueError:
                target = now_local.date()
        is_today = target == now_local.date()
        tasks = await task_service.list_tasks(ctx.user, ctx.user_jwt)
        active_tasks = [
            t
            for t in tasks
            if t.status != "completed"
            and (
                (t.due_at is not None and str(t.due_at)[:10] == target.isoformat())
                or (t.due_at is None and is_today)
            )
        ]
        all_events = await calendar_service.list_events(ctx.user, ctx.user_jwt)
        events = [
            e for e in all_events if str(getattr(e, "start_at", ""))[:10] == target.isoformat()
        ]
        prefs = await memory_service.get_relevant_context(
            ctx.user, ctx.user_jwt, "daily schedule preferences goals", limit=3
        )
        agenda = {
            "date": target.isoformat(),
            "timezone": ctx.timezone,
            "active_commitments": [t.model_dump(mode="json") for t in active_tasks[:10]],
            "calendar_events": [e.model_dump(mode="json") for e in events[:10]],
            "preferences": [m.memory.title for m in prefs.memories],
        }
        return ToolExecutionOutcome(
            status="succeeded",
            summary=(
                f"Daily agenda for {now_local.date().isoformat()} ({ctx.timezone}): "
                f"{len(active_tasks)} active commitment(s), {len(events)} calendar event(s)."
            ),
            data=agenda,
        )

    for tool in (
        RegisteredTool(
            "task.create", "task", "Create a commitment/task", TaskCreateRequest, True, _task_create
        ),
        RegisteredTool("task.list", "task", "List commitments", TaskListArgs, False, _task_list),
        RegisteredTool(
            "task.complete", "task", "Mark a commitment completed", TaskIdArgs, True, _task_complete
        ),
        RegisteredTool(
            "task.delete", "task", "Delete a commitment", TaskIdArgs, True, _task_delete
        ),
        RegisteredTool(
            "calendar.list_events",
            "calendar",
            "List calendar events",
            CalendarListArgs,
            False,
            _cal_list,
        ),
        RegisteredTool(
            "calendar.check_availability",
            "calendar",
            "Check slot availability",
            AvailabilityCheckRequest,
            False,
            _cal_availability,
        ),
        RegisteredTool(
            "calendar.create_event",
            "calendar",
            "Schedule a calendar event",
            CalendarEventCreateRequest,
            True,
            _cal_create,
        ),
        RegisteredTool(
            "calendar.reschedule_event",
            "calendar",
            "Reschedule an event",
            CalendarRescheduleArgs,
            True,
            _cal_reschedule,
        ),
        RegisteredTool(
            "calendar.delete_event",
            "calendar",
            "Delete a calendar event",
            CalendarEventIdArgs,
            True,
            _cal_delete,
        ),
        RegisteredTool(
            "email.list_messages",
            "email",
            "List/search Gmail messages",
            EmailListArgs,
            False,
            _email_list,
        ),
        RegisteredTool(
            "email.summarize_message",
            "email",
            "Summarize an email",
            EmailMessageIdArgs,
            False,
            _email_summarize,
        ),
        RegisteredTool(
            "email.create_draft",
            "email",
            "Create an email draft awaiting approval",
            EmailDraftCreateRequest,
            True,
            _email_create_draft,
        ),
        RegisteredTool(
            "email.reply_draft",
            "email",
            "Draft a reply awaiting approval",
            EmailReplyArgs,
            True,
            _email_reply_draft,
        ),
        RegisteredTool(
            "email.send_approved_draft",
            "email",
            "Send an approved email draft",
            EmailSendDraftArgs,
            True,
            _email_send,
        ),
        RegisteredTool("web.search", "web", "Search the web", WebSearchRequest, False, _web_search),
        RegisteredTool(
            "web.discover_opportunities",
            "web",
            "Discover opportunities",
            WebDiscoverArgs,
            False,
            _web_discover,
        ),
        RegisteredTool(
            "memory.create",
            "memory",
            "Save a personal memory",
            MemoryCreateRequest,
            True,
            _memory_create,
        ),
        RegisteredTool(
            "memory.search",
            "memory",
            "Search personal memories",
            MemoryContextRequest,
            False,
            _memory_search,
        ),
        RegisteredTool(
            "agenda.daily_summary",
            "agenda",
            "Generate daily agenda",
            DailyAgendaArgs,
            False,
            _agenda_daily,
        ),
    ):
        registry.register(tool)

    return registry


def resolve_relative_window(
    phrase: str, timezone: str = "Asia/Kolkata"
) -> tuple[datetime, datetime]:
    """Resolve simple relative date phrases like 'today' or 'tomorrow' in user's timezone."""
    tz = ZoneInfo(timezone)
    now_local = datetime.now(UTC).astimezone(tz)
    base_date = now_local.date() + (
        timedelta(days=1) if "tomorrow" in phrase.lower() else timedelta(0)
    )
    start = datetime(base_date.year, base_date.month, base_date.day, 10, 0, tzinfo=tz)
    return start, start + timedelta(hours=1)
