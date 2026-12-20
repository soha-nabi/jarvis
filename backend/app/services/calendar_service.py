from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any, TypeVar
from uuid import UUID
from zoneinfo import ZoneInfo

from app.core.exceptions import BadRequestError
from app.core.security import AuthenticatedUser
from app.integrations.google_calendar import GoogleCalendarClient, GoogleTokenExpiredError
from app.repositories.calendar import CalendarEventRepository
from app.repositories.commitments import CommitmentRepository
from app.schemas.calendar import (
    DEFAULT_TIMEZONE,
    AvailabilityCheckRequest,
    AvailabilityCheckResponse,
    CalendarEventCreateRequest,
    CalendarEventRecord,
    CalendarEventUpdateRequest,
    CalendarRescheduleRequest,
    CalendarSyncResponse,
    TimeSlotSuggestion,
    ensure_aware_datetime,
)
from app.services.google_oauth_service import GoogleOAuthService
from app.services.memory_service import MemoryContextProvider

T = TypeVar("T")


def _parse_iso_dt(value: str, fallback_tz: str = DEFAULT_TIMEZONE) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return ensure_aware_datetime(dt, fallback_tz)


def events_overlap(
    a_start: datetime,
    a_end: datetime,
    b_start: datetime,
    b_end: datetime,
) -> bool:
    return a_start < b_end and b_start < a_end


class CalendarService:
    """Business logic for JARVIS Calendar & Scheduling Engine."""

    def __init__(
        self,
        event_repo: CalendarEventRepository,
        commitment_repo: CommitmentRepository,
        oauth_service: GoogleOAuthService,
        google_client: GoogleCalendarClient,
        memory_provider: MemoryContextProvider | None = None,
    ) -> None:
        self._event_repo = event_repo
        self._commitment_repo = commitment_repo
        self._oauth_service = oauth_service
        self._google_client = google_client
        self._memory = memory_provider

    async def _with_google_token(
        self,
        owner_id: UUID,
        fn: Callable[[str], Awaitable[T]],
    ) -> T | None:
        token = await self._oauth_service.get_valid_access_token(owner_id)
        if not token:
            return None
        try:
            return await fn(token)
        except GoogleTokenExpiredError:
            refreshed = await self._oauth_service.get_valid_access_token(
                owner_id, force_refresh=True
            )
            if not refreshed:
                return None
            return await fn(refreshed)

    def _find_conflicts(
        self,
        start_at: datetime,
        end_at: datetime,
        events: list[CalendarEventRecord],
        *,
        exclude_event_id: UUID | None = None,
    ) -> list[CalendarEventRecord]:
        conflicts: list[CalendarEventRecord] = []
        for ev in events:
            if exclude_event_id is not None and ev.id == exclude_event_id:
                continue
            if ev.status == "cancelled":
                continue
            ev_start = _parse_iso_dt(ev.start_at, ev.timezone)
            ev_end = _parse_iso_dt(ev.end_at, ev.timezone)
            if events_overlap(start_at, end_at, ev_start, ev_end):
                conflicts.append(ev)
        return conflicts

    def _suggest_alternative_slots(
        self,
        requested_start: datetime,
        duration: timedelta,
        events: list[CalendarEventRecord],
        *,
        timezone: str,
        max_suggestions: int,
        exclude_event_id: UUID | None = None,
    ) -> list[TimeSlotSuggestion]:
        tz = ZoneInfo(timezone)
        cursor = requested_start.astimezone(tz) + timedelta(minutes=30)
        # Align cursor to 15-minute boundary for clean suggestions
        minute_rem = cursor.minute % 15
        if minute_rem:
            cursor += timedelta(minutes=15 - minute_rem)
        cursor = cursor.replace(second=0, microsecond=0)

        suggestions: list[TimeSlotSuggestion] = []
        horizon = cursor + timedelta(days=7)

        while cursor < horizon and len(suggestions) < max_suggestions:
            if cursor.hour < 8:
                cursor = cursor.replace(hour=8, minute=0)
            elif cursor.hour >= 21:
                cursor = (cursor + timedelta(days=1)).replace(hour=8, minute=0)
                continue

            candidate_end = cursor + duration
            end_local = candidate_end.astimezone(tz)
            if end_local.hour >= 22 and end_local.date() == cursor.date():
                cursor = (cursor + timedelta(days=1)).replace(hour=8, minute=0)
                continue

            if not self._find_conflicts(
                cursor, candidate_end, events, exclude_event_id=exclude_event_id
            ):
                suggestions.append(
                    TimeSlotSuggestion(
                        start_at=cursor.isoformat(),
                        end_at=candidate_end.isoformat(),
                        timezone=timezone,
                    )
                )
                cursor = candidate_end
            else:
                cursor += timedelta(minutes=30)

        return suggestions

    async def list_events(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        include_cancelled: bool = False,
    ) -> list[CalendarEventRecord]:
        return await self._event_repo.list_for_user(
            user, user_jwt, include_cancelled=include_cancelled
        )

    async def get_event(
        self,
        event_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CalendarEventRecord:
        return await self._event_repo.get_by_id_for_user(event_id, user, user_jwt)

    async def check_availability(
        self,
        data: AvailabilityCheckRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> AvailabilityCheckResponse:
        events = await self._event_repo.list_for_user(user, user_jwt)
        conflicts = self._find_conflicts(data.start_at, data.end_at, events)
        suggestions: list[TimeSlotSuggestion] = []
        if conflicts:
            suggestions = self._suggest_alternative_slots(
                data.start_at,
                data.end_at - data.start_at,
                events,
                timezone=data.timezone,
                max_suggestions=data.max_suggestions,
            )
        return AvailabilityCheckResponse(
            available=len(conflicts) == 0,
            has_conflict=len(conflicts) > 0,
            conflicts=conflicts,
            suggested_slots=suggestions,
        )

    async def create_event(
        self,
        data: CalendarEventCreateRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CalendarEventRecord:
        if data.commitment_id is not None:
            await self._commitment_repo.get_by_id_for_user(
                data.commitment_id, user, user_jwt, include_followups=False
            )

        existing = await self._event_repo.list_for_user(user, user_jwt)
        conflicts = self._find_conflicts(data.start_at, data.end_at, existing)

        external_event_id: str | None = None
        meeting_link: str | None = None
        source = "jarvis"

        if data.sync_to_google:
            g_event = await self._with_google_token(
                user.user_id,
                lambda token: self._google_client.create_event(
                    token,
                    summary=data.title,
                    description=data.description,
                    start_at=data.start_at.isoformat(),
                    end_at=data.end_at.isoformat(),
                    timezone=data.timezone,
                ),
            )
            if g_event is not None:
                external_event_id = g_event.get("id")
                meeting_link = g_event.get("hangoutLink")
                source = "google_calendar"

        payload: dict[str, Any] = {
            "external_event_id": external_event_id,
            "commitment_id": str(data.commitment_id) if data.commitment_id else None,
            "title": data.title,
            "description": data.description,
            "start_at": data.start_at.isoformat(),
            "end_at": data.end_at.isoformat(),
            "timezone": data.timezone,
            "meeting_link": meeting_link,
            "source": source,
            "status": "confirmed",
            "has_conflict": len(conflicts) > 0,
        }
        return await self._event_repo.create_for_user(payload, user, user_jwt)

    async def update_event(
        self,
        event_id: UUID,
        data: CalendarEventUpdateRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CalendarEventRecord:
        existing = await self._event_repo.get_by_id_for_user(event_id, user, user_jwt)
        fields = data.model_fields_set

        if "commitment_id" in fields and data.commitment_id is not None:
            await self._commitment_repo.get_by_id_for_user(
                data.commitment_id, user, user_jwt, include_followups=False
            )

        effective_tz = data.timezone or existing.timezone or DEFAULT_TIMEZONE
        new_start = data.start_at or _parse_iso_dt(existing.start_at, effective_tz)
        new_end = data.end_at or _parse_iso_dt(existing.end_at, effective_tz)
        if new_end <= new_start:
            raise BadRequestError("end_at must be after start_at")

        all_events = await self._event_repo.list_for_user(user, user_jwt)
        conflicts = self._find_conflicts(
            new_start, new_end, all_events, exclude_event_id=event_id
        )

        payload: dict[str, Any] = {"has_conflict": len(conflicts) > 0}
        google_patch: dict[str, Any] = {}

        if "title" in fields and data.title is not None:
            payload["title"] = data.title
            google_patch["summary"] = data.title
        if "description" in fields:
            payload["description"] = data.description
            google_patch["description"] = data.description
        if "timezone" in fields and data.timezone is not None:
            payload["timezone"] = data.timezone
        if "start_at" in fields:
            payload["start_at"] = new_start.isoformat()
            google_patch["start"] = {"dateTime": new_start.isoformat(), "timeZone": effective_tz}
        if "end_at" in fields:
            payload["end_at"] = new_end.isoformat()
            google_patch["end"] = {"dateTime": new_end.isoformat(), "timeZone": effective_tz}
        if "status" in fields and data.status is not None:
            payload["status"] = data.status
            if data.status == "cancelled":
                google_patch["status"] = "cancelled"
        if "commitment_id" in fields:
            payload["commitment_id"] = str(data.commitment_id) if data.commitment_id else None

        if existing.external_event_id and google_patch:
            ext_id = existing.external_event_id
            await self._with_google_token(
                user.user_id,
                lambda token: self._google_client.update_event(token, ext_id, google_patch),
            )

        return await self._event_repo.update_for_user(event_id, payload, user, user_jwt)

    async def reschedule_event(
        self,
        event_id: UUID,
        data: CalendarRescheduleRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CalendarEventRecord:
        update_req = CalendarEventUpdateRequest(
            start_at=data.start_at,
            end_at=data.end_at,
            timezone=data.timezone,
        )
        return await self.update_event(event_id, update_req, user, user_jwt)

    async def delete_event(
        self,
        event_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> None:
        existing = await self._event_repo.get_by_id_for_user(event_id, user, user_jwt)
        if existing.external_event_id:
            ext_id = existing.external_event_id
            await self._with_google_token(
                user.user_id,
                lambda token: self._google_client.delete_event(token, ext_id),
            )
        await self._event_repo.delete_for_user(event_id, user, user_jwt)

    async def sync_from_google(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CalendarSyncResponse:
        now = datetime.now(UTC)
        time_min = (now - timedelta(days=1)).isoformat()
        time_max = (now + timedelta(days=14)).isoformat()

        items = await self._with_google_token(
            user.user_id,
            lambda token: self._google_client.list_events(
                token, time_min=time_min, time_max=time_max
            ),
        )
        if items is None:
            raise BadRequestError("Google Calendar is not connected. Complete OAuth first.")

        synced_records: list[CalendarEventRecord] = []
        for item in items:
            ext_id = item.get("id")
            if not ext_id:
                continue
            start_obj = item.get("start") or {}
            end_obj = item.get("end") or {}
            start_raw = start_obj.get("dateTime") or (
                f"{start_obj['date']}T09:00:00+05:30" if start_obj.get("date") else None
            )
            end_raw = end_obj.get("dateTime") or (
                f"{end_obj['date']}T10:00:00+05:30" if end_obj.get("date") else None
            )
            if not start_raw or not end_raw:
                continue

            tz = start_obj.get("timeZone") or DEFAULT_TIMEZONE
            payload = {
                "title": item.get("summary") or "Untitled event",
                "description": item.get("description"),
                "start_at": start_raw,
                "end_at": end_raw,
                "timezone": tz,
                "meeting_link": item.get("hangoutLink"),
                "source": "google_calendar",
                "status": "cancelled" if item.get("status") == "cancelled" else "confirmed",
            }
            rec = await self._event_repo.upsert_google_event_for_user(
                str(ext_id), payload, user, user_jwt
            )
            synced_records.append(rec)

        return CalendarSyncResponse(ok=True, synced=len(synced_records), events=synced_records)
