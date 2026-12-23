"""JARVIS action webhook for the n8n "Master Action Engine" workflow.

Her workflow router fans out to these action names:

    create_task, get_agenda, check_availability, create_event, reschedule,
    draft_email, send_email, search_web, save_memory

This endpoint accepts exactly that vocabulary and dispatches each action to the
same typed tool the dashboard chat uses, so both entry points share validation,
the approval policy and the audit trail.

Auth: header `X-Jarvis-Key` (or `X-N8N-Secret`), compared in constant time
against JARVIS_ACTION_KEY, falling back to N8N_WEBHOOK_SECRET.

Owner: every action runs for one user. Send `phone` (E.164, the WhatsApp number
linked to the account) or `user_id`. An unlinked number returns owner_not_linked
with instructions, never a silent write to nowhere.
"""

from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from app.agents.approval_policy import ApprovalPolicy
from app.agents.tool_registry import ToolContext, ToolRegistry, build_tool_registry
from app.core.config import Settings
from app.core.dependencies import (
    get_app_settings,
    get_agent_repository,
    get_calendar_service,
    get_email_service,
    get_kipps_n8n_repository,
    get_memory_service,
    get_rate_limiter,
    get_replay_store,
    get_supabase_client,
    get_task_service,
    get_web_intelligence_service,
)
from app.core.rate_limit import SlidingWindowRateLimiter, client_ip_key
from app.core.security import AuthenticatedUser
from app.core.webhook_security import DuplicateWebhookError, ReplayStore, verify_shared_secret
from app.integrations.kipps_client import normalize_phone_e164
from app.integrations.supabase_client import SupabaseClient
from app.repositories.agent import AgentRepository
from app.repositories.calendar import SupabaseOAuthConnectionRepository
from app.repositories.kipps_n8n import KippsN8nRepository
from app.schemas.email import ApprovalRequestRecord

jarvis_actions_router = APIRouter(prefix="/jarvis", tags=["JARVIS Actions (n8n)"])

# action name -> (tool name, needs Google connected)
ACTION_MAP: dict[str, tuple[str, bool]] = {
    "create_task": ("task.create", False),
    "get_agenda": ("agenda.daily_summary", False),
    "check_availability": ("calendar.check_availability", True),
    "create_event": ("calendar.create_event", True),
    "reschedule_event": ("calendar.reschedule_event", True),
    "draft_email": ("email.create_draft", True),
    "send_email": ("email.send_approved_draft", True),
    "search_web": ("web.search", False),
    "save_memory": ("memory.create", False),
}

# Aliases exist because the action name is hand-wired in n8n: a near miss must
# not become a silent dead end. Keys are already normalised by _normalise().
ACTION_ALIASES: dict[str, str] = {
    "reschedule": "reschedule_event",
    "reschedule_calendar_event": "reschedule_event",
    "calendar_reschedule": "reschedule_event",
    "move_event": "reschedule_event",
    "task_create": "create_task",
    "add_task": "create_task",
    "create_commitment": "create_task",
    "agenda": "get_agenda",
    "daily_agenda": "get_agenda",
    "get_daily_agenda": "get_agenda",
    "availability": "check_availability",
    "check_calendar_availability": "check_availability",
    "create_calendar_event": "create_event",
    "add_event": "create_event",
    "email_draft": "draft_email",
    "create_email_draft": "draft_email",
    "email_send": "send_email",
    "send_draft": "send_email",
    "web_search": "search_web",
    "find_opportunities": "search_web",
    "discover_opportunities": "search_web",
    "memory_create": "save_memory",
    "create_memory": "save_memory",
    "remember": "save_memory",
    "health": "health_check",
    "healthcheck": "health_check",
    "ping": "health_check",
    "status": "health_check",
}

SUPPORTED_ACTIONS: tuple[str, ...] = ("health_check", *sorted(ACTION_MAP))


def _normalise(name: str) -> str:
    cleaned = name.strip().lower().replace("-", "_").replace(" ", "_")
    return ACTION_ALIASES.get(cleaned, cleaned)

ActionStatus = Literal[
    "succeeded",
    "pending_approval",
    "failed",
    "unsupported_action",
    "owner_required",
    "owner_not_linked",
    "invalid_arguments",
    "google_not_connected",
    "web_search_not_configured",
    "duplicate",
]


class JarvisActionRequest(BaseModel):
    """Accept both {action, arguments:{...}} and flat n8n field mapping."""

    model_config = ConfigDict(extra="allow")

    action: str = Field(min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)
    phone: str | None = None
    user_id: UUID | None = None
    timezone: str = "Asia/Kolkata"
    idempotency_key: str | None = Field(default=None, max_length=128)

    def resolved_arguments(self) -> dict[str, Any]:
        if self.arguments:
            return self.arguments
        reserved = {"action", "arguments", "phone", "user_id", "timezone", "idempotency_key"}
        return {k: v for k, v in (self.model_extra or {}).items() if k not in reserved}


class JarvisActionResponse(BaseModel):
    ok: bool
    action: str
    status: ActionStatus
    message: str
    data: dict[str, Any] = Field(default_factory=dict)
    approval_id: str | None = None
    execution_id: str | None = None
    available_actions: list[str] | None = None


def _registry(
    task_service: Annotated[Any, Depends(get_task_service)],
    calendar_service: Annotated[Any, Depends(get_calendar_service)],
    email_service: Annotated[Any, Depends(get_email_service)],
    web_service: Annotated[Any, Depends(get_web_intelligence_service)],
    memory_service: Annotated[Any, Depends(get_memory_service)],
) -> ToolRegistry:
    return build_tool_registry(
        task_service=task_service,
        calendar_service=calendar_service,
        email_service=email_service,
        web_service=web_service,
        memory_service=memory_service,
    )


async def _resolve_owner(
    payload: JarvisActionRequest,
    repo: KippsN8nRepository,
) -> UUID | None:
    if payload.user_id is not None:
        return payload.user_id
    if not payload.phone:
        return None
    phone = normalize_phone_e164(payload.phone)
    if len(phone) < 8:
        return None
    return await repo.find_verified_owner_by_phone(phone)


def _error(
    action: str,
    status: ActionStatus,
    message: str,
    *,
    data: dict[str, Any] | None = None,
    available: list[str] | None = None,
) -> JarvisActionResponse:
    return JarvisActionResponse(
        ok=False,
        action=action,
        status=status,
        message=message,
        data=data or {},
        available_actions=available,
    )


@jarvis_actions_router.post("/action", response_model=JarvisActionResponse)
async def run_jarvis_action(
    payload: JarvisActionRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    store: Annotated[ReplayStore, Depends(get_replay_store)],
    limiter: Annotated[SlidingWindowRateLimiter, Depends(get_rate_limiter)],
    kipps_repo: Annotated[KippsN8nRepository, Depends(get_kipps_n8n_repository)],
    registry: Annotated[ToolRegistry, Depends(_registry)],
    agent_repo: Annotated[AgentRepository, Depends(get_agent_repository)],
    supabase_client: Annotated[SupabaseClient, Depends(get_supabase_client)],
) -> JarvisActionResponse:
    """Run one named JARVIS action for the linked user. Used by n8n."""
    limiter.check(f"jarvis_action:{client_ip_key(request)}")

    expected = settings.jarvis_action_key.get_secret_value() or (
        settings.n8n_webhook_secret.get_secret_value()
    )
    verify_shared_secret(
        request.headers.get("x-jarvis-key") or request.headers.get("x-n8n-secret"),
        expected,
        provider="JARVIS action",
    )

    action = _normalise(payload.action)

    if action == "health_check":
        return JarvisActionResponse(
            ok=True,
            action="health_check",
            status="succeeded",
            message="JARVIS action webhook is reachable.",
            data={
                "backend": "ok",
                "environment": settings.environment,
                "version": settings.app_version,
                "server_time": datetime.now(UTC).isoformat(),
                "supported_actions": list(SUPPORTED_ACTIONS),
                "chat_planner": "gemini" if settings.has_secret(settings.gemini_api_key) else "rule_based",
                "web_search_provider": (
                    "tavily"
                    if settings.has_secret(settings.tavily_api_key)
                    else "linkup"
                    if settings.has_secret(settings.linkup_api_key)
                    else "none"
                ),
            },
        )

    if action not in ACTION_MAP:
        return _error(
            action,
            "unsupported_action",
            f"Unknown action '{payload.action}'. Use one of the supported actions.",
            available=list(SUPPORTED_ACTIONS),
        )

    tool_name, needs_google = ACTION_MAP[action]

    idem = payload.idempotency_key or request.headers.get("x-idempotency-key")
    if idem:
        try:
            if store.seen_or_record(f"jarvis_action:{idem.strip()}", 300):
                raise DuplicateWebhookError()
        except DuplicateWebhookError:
            return _error(
                action,
                "duplicate",
                "This idempotency key was already processed.",
            )

    owner_id = await _resolve_owner(payload, kipps_repo)
    if owner_id is None:
        if not payload.phone and payload.user_id is None:
            return _error(
                action,
                "owner_required",
                "Send 'phone' (the WhatsApp number linked to the JARVIS account) or 'user_id'.",
            )
        return _error(
            action,
            "owner_not_linked",
            "That phone number is not linked to a JARVIS account. Open the dashboard, generate a "
            "link code, and send 'LINK <code>' from WhatsApp once.",
        )

    if needs_google:
        connected = await _google_connected(supabase_client, owner_id)
        if connected is False:
            return _error(
                action,
                "google_not_connected",
                "Google is not connected for this account, so this action cannot run. Open the "
                "dashboard Integrations tab and connect Google Calendar and Gmail.",
            )

    if action == "search_web" and not (
        settings.has_secret(settings.tavily_api_key) or settings.has_secret(settings.linkup_api_key)
    ):
        return _error(
            action,
            "web_search_not_configured",
            "No web search provider is configured. Set TAVILY_API_KEY or LINKUP_API_KEY on the "
            "backend.",
        )

    tool = registry.get(tool_name)
    try:
        validated = tool.args_schema.model_validate(payload.resolved_arguments())
    except Exception as exc:  # pydantic ValidationError
        return _error(
            action,
            "invalid_arguments",
            f"Arguments for '{action}' did not validate: {exc}",
        )

    execution_id = uuid4()
    user = AuthenticatedUser(user_id=owner_id, role="authenticated")
    ctx = ToolContext(user=user, user_jwt="", timezone=payload.timezone)

    decision = ApprovalPolicy().evaluate(tool.name)
    if decision.requires_approval:
        approval = await agent_repo.create_approval_for_user(
            {
                "action_type": decision.action_type,
                "title": f"Approve {action}",
                "summary": decision.reason,
                "payload": {
                    "action": action,
                    "tool_name": tool.name,
                    "arguments": validated.model_dump(mode="json"),
                    "execution_id": str(execution_id),
                    "source": "n8n",
                },
                "status": "pending",
            },
            user,
            "",
        )
        return JarvisActionResponse(
            ok=True,
            action=action,
            status="pending_approval",
            message=(
                "Queued for the user's approval. They can approve it in the dashboard or by "
                "replying APPROVE <approval_id> on WhatsApp."
            ),
            data={"approval_id": str(approval.id)},
            approval_id=str(approval.id),
            execution_id=str(execution_id),
        )

    try:
        outcome = await tool.handler(validated, ctx)
    except Exception as exc:  # noqa: BLE001 - the workflow needs a readable reason
        return _error(
            action,
            "failed",
            f"{action} failed: {exc}",
            data={"tool": tool.name},
        )

    if outcome.status == "failed":
        return _error(
            action,
            "failed",
            outcome.summary,
            data={**outcome.data, "tool": tool.name},
        )

    return JarvisActionResponse(
        ok=True,
        action=action,
        status="succeeded" if outcome.status == "succeeded" else "pending_approval",
        message=outcome.summary,
        data={**outcome.data, "tool": tool.name},
        approval_id=str(outcome.approval_id) if outcome.approval_id else None,
        execution_id=str(execution_id),
    )


async def _google_connected(client: SupabaseClient, owner_id: UUID) -> bool | None:
    """True when Google is connected, False when it is not, None when unknown."""
    try:
        repo = SupabaseOAuthConnectionRepository(client, None)
        return await repo.get_google_connection(owner_id) is not None
    except Exception:  # noqa: BLE001 - never block the action on a probe failure
        return None


__all__ = [
    "ACTION_ALIASES",
    "ACTION_MAP",
    "SUPPORTED_ACTIONS",
    "JarvisActionRequest",
    "JarvisActionResponse",
    "jarvis_actions_router",
]
