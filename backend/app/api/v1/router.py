from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.api.v1.agent import agent_router
from app.api.v1.calendar import calendar_router, oauth_router
from app.api.v1.diagnostics import diagnostics_router
from app.api.v1.email import email_router
from app.api.v1.jarvis_actions import jarvis_actions_router
from app.api.v1.kipps_n8n import automation_router, kipps_router, webhooks_router
from app.api.v1.memory import memory_router
from app.api.v1.tasks import tasks_router
from app.api.v1.web import web_router
from app.core.authorization import get_effective_roles, require_roles
from app.core.config import Settings
from app.core.dependencies import (
    get_app_settings,
    get_commitment_repository,
    get_rate_limiter,
    get_replay_store,
)
from app.core.rate_limit import SlidingWindowRateLimiter, client_ip_key
from app.core.security import AuthenticatedUser, get_current_user, get_raw_bearer_token
from app.core.webhook_security import ReplayStore, verify_kipps_webhook, verify_n8n_webhook
from app.repositories.commitments import (
    CommitmentRecord,
    CommitmentRepository,
    UserProfileResponse,
)

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(tasks_router)
api_v1_router.include_router(oauth_router)
api_v1_router.include_router(calendar_router)
api_v1_router.include_router(email_router)
api_v1_router.include_router(web_router)
api_v1_router.include_router(memory_router)
api_v1_router.include_router(agent_router)
api_v1_router.include_router(diagnostics_router)
api_v1_router.include_router(jarvis_actions_router)
api_v1_router.include_router(kipps_router)
api_v1_router.include_router(automation_router)
api_v1_router.include_router(webhooks_router)


class ApiMetaResponse(BaseModel):
    service: str
    version: str
    api_version: str


class WebhookAuthResponse(BaseModel):
    ok: bool
    provider: str
    idempotency_key: str | None = None


@api_v1_router.get("/meta", response_model=ApiMetaResponse, tags=["System"])
async def get_api_meta(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ApiMetaResponse:
    """Return API version metadata."""
    return ApiMetaResponse(
        service=settings.app_name,
        version=settings.app_version,
        api_version="v1",
    )


@api_v1_router.get("/me", response_model=UserProfileResponse, tags=["Auth"])
async def get_my_profile(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> UserProfileResponse:
    """Return authenticated user identity derived from verified Supabase JWT."""
    return UserProfileResponse(
        user_id=current_user.user_id,
        email=current_user.email,
        role=current_user.role,
        roles=sorted(get_effective_roles(current_user)),
        aal=current_user.aal,
    )


@api_v1_router.get(
    "/me/commitments",
    response_model=list[CommitmentRecord],
    tags=["Auth"],
)
async def list_my_commitments(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    repo: Annotated[CommitmentRepository, Depends(get_commitment_repository)],
) -> list[CommitmentRecord]:
    """List commitments owned by the authenticated user via RLS-scoped Supabase query."""
    return await repo.list_for_user(current_user, user_jwt)


@api_v1_router.get(
    "/me/commitments/{commitment_id}",
    response_model=CommitmentRecord,
    tags=["Auth"],
)
async def get_my_commitment(
    commitment_id: UUID,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    repo: Annotated[CommitmentRepository, Depends(get_commitment_repository)],
) -> CommitmentRecord:
    """Fetch a single commitment enforcing both RLS and explicit ownership validation."""
    return await repo.get_by_id_for_user(commitment_id, current_user, user_jwt)


@api_v1_router.get("/admin/status", tags=["Auth"])
async def get_admin_status(
    current_user: Annotated[AuthenticatedUser, Depends(require_roles("service_role", "admin"))],
) -> dict[str, str]:
    """Protected admin endpoint demonstrating deny-by-default RBAC enforcement."""
    return {"status": "authorized", "user_id": str(current_user.user_id)}


@api_v1_router.post("/webhooks/kipps/verify", response_model=WebhookAuthResponse, tags=["Webhooks"])
async def verify_kipps_inbound_webhook(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    store: Annotated[ReplayStore, Depends(get_replay_store)],
    limiter: Annotated[SlidingWindowRateLimiter, Depends(get_rate_limiter)],
) -> WebhookAuthResponse:
    """Authenticate Kipps webhook request with constant-time secret and replay checks."""
    limiter.check(f"kipps:{client_ip_key(request)}")
    idem_key = await verify_kipps_webhook(request, settings, store)
    return WebhookAuthResponse(ok=True, provider="kipps", idempotency_key=idem_key)


@api_v1_router.post("/webhooks/n8n/verify", response_model=WebhookAuthResponse, tags=["Webhooks"])
async def verify_n8n_inbound_webhook(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    store: Annotated[ReplayStore, Depends(get_replay_store)],
    limiter: Annotated[SlidingWindowRateLimiter, Depends(get_rate_limiter)],
) -> WebhookAuthResponse:
    """Authenticate n8n webhook request with constant-time secret and replay checks."""
    limiter.check(f"n8n:{client_ip_key(request)}")
    idem_key = await verify_n8n_webhook(request, settings, store)
    return WebhookAuthResponse(ok=True, provider="n8n", idempotency_key=idem_key)
