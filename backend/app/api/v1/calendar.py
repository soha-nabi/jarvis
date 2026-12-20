from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import RedirectResponse

from app.core.dependencies import get_calendar_service, get_google_oauth_service
from app.core.security import AuthenticatedUser, get_current_user, get_raw_bearer_token
from app.schemas.calendar import (
    AvailabilityCheckRequest,
    AvailabilityCheckResponse,
    CalendarEventCreateRequest,
    CalendarEventRecord,
    CalendarEventUpdateRequest,
    CalendarRescheduleRequest,
    CalendarSyncResponse,
    GoogleOAuthStartResponse,
    GoogleOAuthStatusResponse,
)
from app.services.calendar_service import CalendarService
from app.services.google_oauth_service import GoogleOAuthService

oauth_router = APIRouter(prefix="/oauth/google", tags=["Google OAuth"])
calendar_router = APIRouter(prefix="/calendar", tags=["Calendar"])


@oauth_router.get("/start", response_model=GoogleOAuthStartResponse)
async def start_google_oauth(
    request: Request,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    oauth_service: Annotated[GoogleOAuthService, Depends(get_google_oauth_service)],
) -> GoogleOAuthStartResponse:
    """Start per-user Google OAuth flow with signed CSRF/replay-protected state."""
    base_url = str(request.base_url).rstrip("/")
    return oauth_service.start_oauth(current_user, fallback_base_url=base_url)


@oauth_router.get("/callback")
async def google_oauth_callback(
    request: Request,
    oauth_service: Annotated[GoogleOAuthService, Depends(get_google_oauth_service)],
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    """Handle Google OAuth2 callback, verify signed state, and store encrypted tokens."""
    base_url = str(request.base_url).rstrip("/")
    redirect_url = await oauth_service.handle_callback(
        code=code,
        state=state,
        error=error,
        fallback_base_url=base_url,
    )
    return RedirectResponse(url=redirect_url, status_code=status.HTTP_302_FOUND)


@oauth_router.get("/status", response_model=GoogleOAuthStatusResponse)
async def get_google_oauth_status(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    oauth_service: Annotated[GoogleOAuthService, Depends(get_google_oauth_service)],
) -> GoogleOAuthStatusResponse:
    """Return Google Calendar OAuth connection status for the authenticated user."""
    return await oauth_service.get_status(current_user)


@oauth_router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_google_oauth(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    oauth_service: Annotated[GoogleOAuthService, Depends(get_google_oauth_service)],
) -> Response:
    """Disconnect Google OAuth and remove stored encrypted tokens."""
    await oauth_service.disconnect(current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@calendar_router.get("/events", response_model=list[CalendarEventRecord])
async def list_calendar_events(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[CalendarService, Depends(get_calendar_service)],
    include_cancelled: bool = False,
) -> list[CalendarEventRecord]:
    """List calendar events owned by the authenticated user."""
    return await service.list_events(
        current_user, user_jwt, include_cancelled=include_cancelled
    )


@calendar_router.post(
    "/events",
    response_model=CalendarEventRecord,
    status_code=status.HTTP_201_CREATED,
)
async def create_calendar_event(
    payload: CalendarEventCreateRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[CalendarService, Depends(get_calendar_service)],
) -> CalendarEventRecord:
    """Create a calendar event with conflict detection and optional commitment link."""
    return await service.create_event(payload, current_user, user_jwt)


@calendar_router.get("/events/{event_id}", response_model=CalendarEventRecord)
async def get_calendar_event(
    event_id: UUID,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[CalendarService, Depends(get_calendar_service)],
) -> CalendarEventRecord:
    """Fetch a single calendar event owned by the authenticated user."""
    return await service.get_event(event_id, current_user, user_jwt)


@calendar_router.patch("/events/{event_id}", response_model=CalendarEventRecord)
async def update_calendar_event(
    event_id: UUID,
    payload: CalendarEventUpdateRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[CalendarService, Depends(get_calendar_service)],
) -> CalendarEventRecord:
    """Update a calendar event owned by the authenticated user."""
    return await service.update_event(event_id, payload, current_user, user_jwt)


@calendar_router.post("/events/{event_id}/reschedule", response_model=CalendarEventRecord)
async def reschedule_calendar_event(
    event_id: UUID,
    payload: CalendarRescheduleRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[CalendarService, Depends(get_calendar_service)],
) -> CalendarEventRecord:
    """Reschedule a calendar event with conflict detection."""
    return await service.reschedule_event(event_id, payload, current_user, user_jwt)


@calendar_router.delete("/events/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_calendar_event(
    event_id: UUID,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[CalendarService, Depends(get_calendar_service)],
) -> Response:
    """Delete a calendar event owned by the authenticated user."""
    await service.delete_event(event_id, current_user, user_jwt)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@calendar_router.post("/availability", response_model=AvailabilityCheckResponse)
async def check_calendar_availability(
    payload: AvailabilityCheckRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[CalendarService, Depends(get_calendar_service)],
) -> AvailabilityCheckResponse:
    """Check time-slot availability, conflicts, and alternative slot suggestions."""
    return await service.check_availability(payload, current_user, user_jwt)


@calendar_router.post("/sync", response_model=CalendarSyncResponse)
async def sync_google_calendar(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[CalendarService, Depends(get_calendar_service)],
) -> CalendarSyncResponse:
    """Sync upcoming events from Google Calendar into calendar_events."""
    return await service.sync_from_google(current_user, user_jwt)
