from typing import Annotated

from fastapi import APIRouter, Body, Depends, Request, Response, status

from app.core.config import Settings
from app.core.dependencies import (
    get_app_settings,
    get_automation_service,
    get_kipps_client,
    get_kipps_service,
    get_rate_limiter,
    get_replay_store,
    get_web_intelligence_service,
)
from app.core.rate_limit import SlidingWindowRateLimiter, client_ip_key
from app.core.security import AuthenticatedUser, get_current_user, get_raw_bearer_token
from app.core.webhook_security import ReplayStore, verify_kipps_webhook, verify_n8n_webhook
from app.integrations.kipps_client import KippsClient
from app.schemas.kipps_n8n import (
    AutomationRunRequest,
    AutomationRunResponse,
    FollowUpScheduleRequest,
    KippsCrmSyncRequest,
    KippsCrmSyncResponse,
    KippsInboundWebhookRequest,
    KippsInboundWebhookResponse,
    KippsPublicSearchRequest,
    KippsPublicSearchResponse,
    KippsPublicSearchResult,
    ScheduledFollowupRecord,
    WhatsAppLinkResponse,
)
from app.schemas.web_intelligence import WebSearchRequest
from app.services.automation_service import AutomationService
from app.services.kipps_service import KippsService
from app.services.web_intelligence_service import WebIntelligenceService

kipps_router = APIRouter(prefix="/kipps", tags=["Kipps.AI"])
automation_router = APIRouter(prefix="/automation", tags=["n8n & Automation"])
webhooks_router = APIRouter(prefix="/webhooks", tags=["Webhooks"])


@kipps_router.post("/search", response_model=KippsPublicSearchResponse)
async def kipps_public_search(
    request: Request,
    payload: KippsPublicSearchRequest,
    settings: Annotated[Settings, Depends(get_app_settings)],
    store: Annotated[ReplayStore, Depends(get_replay_store)],
    limiter: Annotated[SlidingWindowRateLimiter, Depends(get_rate_limiter)],
    service: Annotated[WebIntelligenceService, Depends(get_web_intelligence_service)],
) -> KippsPublicSearchResponse:
    """Search public web information only; no account or private-data context is accepted."""
    limiter.check(f"kipps_search:{client_ip_key(request)}")
    await verify_kipps_webhook(request, settings, store, derive_key_from_body=False)
    result = await service.search(WebSearchRequest(query=payload.query, summarize=False))
    return KippsPublicSearchResponse(results=[
        KippsPublicSearchResult(title=hit.title, description=hit.snippet, source_url=hit.url)
        for hit in result.results
    ])


@kipps_router.post("/whatsapp/link", response_model=WhatsAppLinkResponse)
async def generate_whatsapp_link_code(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[KippsService, Depends(get_kipps_service)],
) -> WhatsAppLinkResponse:
    """Generate a cryptographic 6-digit verification code to link WhatsApp."""
    return await service.generate_link_code(current_user, user_jwt)


@kipps_router.delete("/whatsapp/link", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_whatsapp_link(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[KippsService, Depends(get_kipps_service)],
) -> Response:
    """Revoke the authenticated user's WhatsApp link."""
    await service.revoke_link(current_user, user_jwt)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@kipps_router.get("/whatsapp/status", response_model=WhatsAppLinkResponse)
async def get_whatsapp_link_status(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[KippsService, Depends(get_kipps_service)],
) -> WhatsAppLinkResponse:
    """Return the authenticated user's WhatsApp link status."""
    return await service.get_link_status(current_user, user_jwt)


@kipps_router.post("/crm/sync", response_model=KippsCrmSyncResponse)
async def sync_kipps_crm(
    payload: KippsCrmSyncRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[KippsService, Depends(get_kipps_service)],
) -> KippsCrmSyncResponse:
    """Create/update Kipps CRM contact, tags, custom fields, stage, and optional voice fallback."""
    return await service.sync_crm_contact(payload, current_user, user_jwt)


@kipps_router.get("/test")
async def test_kipps_credentials(
    _current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    client: Annotated[KippsClient, Depends(get_kipps_client)],
) -> dict[str, object]:
    """Verify Kipps API key against https://backend.kipps.ai/test/."""
    res = await client.verify_credentials()
    return {
        "ok": res.ok,
        "configured": res.configured,
        "status_code": res.status_code,
        "error": res.error,
    }


@webhooks_router.post("/kipps/inbound", response_model=KippsInboundWebhookResponse)
async def kipps_inbound_webhook(
    request: Request,
    payload: KippsInboundWebhookRequest,
    settings: Annotated[Settings, Depends(get_app_settings)],
    store: Annotated[ReplayStore, Depends(get_replay_store)],
    limiter: Annotated[SlidingWindowRateLimiter, Depends(get_rate_limiter)],
    service: Annotated[KippsService, Depends(get_kipps_service)],
) -> KippsInboundWebhookResponse:
    """Authenticated inbound webhook for Kipps WhatsApp messages and voice transcripts."""
    limiter.check(f"kipps_in:{client_ip_key(request)}")
    idem_key = await verify_kipps_webhook(request, settings, store)
    return await service.handle_inbound_webhook(
        payload, event_id=idem_key or payload.event_id
    )


@automation_router.get("/followups", response_model=list[ScheduledFollowupRecord])
async def list_followups(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[AutomationService, Depends(get_automation_service)],
) -> list[ScheduledFollowupRecord]:
    """List scheduled follow-ups owned by the authenticated user."""
    return await service.list_followups(current_user, user_jwt)


@automation_router.post(
    "/followups",
    response_model=ScheduledFollowupRecord,
    status_code=status.HTTP_201_CREATED,
)
async def schedule_followup(
    payload: FollowUpScheduleRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[AutomationService, Depends(get_automation_service)],
) -> ScheduledFollowupRecord:
    """Schedule a proactive WhatsApp or voice follow-up reminder/check/agenda."""
    return await service.schedule_followup(payload, current_user, user_jwt)


@automation_router.post("/run", response_model=AutomationRunResponse)
async def run_user_automations(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[AutomationService, Depends(get_automation_service)],
    payload: Annotated[AutomationRunRequest | None, Body()] = None,
) -> AutomationRunResponse:
    """Run proactive reminders, overdue checks, and daily agenda for the authenticated user."""
    req = payload or AutomationRunRequest()
    return await service.run_automations(req, owner_id=current_user.user_id)


@automation_router.post("/n8n/run", response_model=AutomationRunResponse)
async def run_n8n_scheduled_automations(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    store: Annotated[ReplayStore, Depends(get_replay_store)],
    limiter: Annotated[SlidingWindowRateLimiter, Depends(get_rate_limiter)],
    service: Annotated[AutomationService, Depends(get_automation_service)],
    payload: Annotated[AutomationRunRequest | None, Body()] = None,
) -> AutomationRunResponse:
    """Authenticated endpoint for n8n JARVIS Action Webhook / Route by Action."""
    limiter.check(f"n8n_run:{client_ip_key(request)}")
    # A scheduler legitimately repeats an identical body on every run, so this route
    # dedupes only on an explicit idempotency key rather than on the payload hash.
    await verify_n8n_webhook(request, settings, store, derive_key_from_body=False)
    req = payload or AutomationRunRequest()
    return await service.run_automations(req)
