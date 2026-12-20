from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.authorization import enforce_resource_ownership
from app.core.crypto import TokenEncryptor
from app.core.exceptions import ExternalServiceError, NotFoundError
from app.core.security import AuthenticatedUser
from app.integrations.supabase_client import SupabaseClient
from app.schemas.calendar import CalendarEventRecord

CALENDAR_EVENT_SELECT = (
    "id,owner_id,external_event_id,commitment_id,title,description,"
    "start_at,end_at,timezone,meeting_link,source,status,has_conflict,created_at,updated_at"
)


class DecryptedOAuthConnection(BaseModel):
    owner_id: UUID
    provider: str = "google"
    google_email: str | None = None
    scopes: list[str] = Field(default_factory=list)
    access_token: str | None = None
    refresh_token: str | None = None
    expires_at: str | None = None


class OAuthConnectionRepository(Protocol):
    async def get_google_connection(self, owner_id: UUID) -> DecryptedOAuthConnection | None: ...

    async def upsert_google_connection(
        self,
        owner_id: UUID,
        *,
        google_email: str | None,
        scopes: list[str],
        access_token: str,
        refresh_token: str | None,
        expires_at: str,
    ) -> None: ...

    async def delete_google_connection(self, owner_id: UUID) -> None: ...

    async def update_integration_status(
        self,
        owner_id: UUID,
        *,
        connected: bool,
        account_label: str | None,
        scopes: list[str],
        last_error: str | None = None,
    ) -> None: ...

    async def get_integration_status(
        self, owner_id: UUID, provider: str = "google_calendar"
    ) -> dict[str, Any] | None: ...


class SupabaseOAuthConnectionRepository:
    """Server-only repository for encrypted oauth_connections & integration_status."""

    def __init__(self, client: SupabaseClient, encryptor: TokenEncryptor | None) -> None:
        self._client = client
        self._encryptor = encryptor

    def _require_encryptor(self) -> TokenEncryptor:
        if self._encryptor is None:
            raise ExternalServiceError(
                "Security",
                "TOKEN_ENCRYPTION_KEY is not configured, so Google Calendar and Gmail cannot "
                "be connected. Add it to the backend environment.",
            )
        return self._encryptor

    async def get_google_connection(self, owner_id: UUID) -> DecryptedOAuthConnection | None:
        resp = await self._client.request(
            "GET",
            "/rest/v1/oauth_connections",
            use_service_role=True,
            params={
                "select": (
                    "owner_id,provider,google_email,scopes,"
                    "access_token_encrypted,refresh_token_encrypted,expires_at"
                ),
                "owner_id": f"eq.{owner_id}",
                "provider": "eq.google",
                "limit": "1",
            },
        )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to load OAuth connection ({resp.status_code})"
            )
        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            return None
        row = rows[0]
        enc_access = row.get("access_token_encrypted")
        enc_refresh = row.get("refresh_token_encrypted")
        return DecryptedOAuthConnection(
            owner_id=UUID(str(row["owner_id"])),
            provider=str(row.get("provider", "google")),
            google_email=row.get("google_email"),
            scopes=list(row.get("scopes") or []),
            access_token=(
                self._require_encryptor().decrypt(enc_access) if enc_access else None
            ),
            refresh_token=(
                self._require_encryptor().decrypt(enc_refresh) if enc_refresh else None
            ),
            expires_at=row.get("expires_at"),
        )

    async def upsert_google_connection(
        self,
        owner_id: UUID,
        *,
        google_email: str | None,
        scopes: list[str],
        access_token: str,
        refresh_token: str | None,
        expires_at: str,
    ) -> None:
        now = datetime.now(UTC).isoformat()
        payload: dict[str, Any] = {
            "owner_id": str(owner_id),
            "provider": "google",
            "google_email": google_email,
            "scopes": scopes,
            "access_token_encrypted": self._require_encryptor().encrypt(access_token),
            "expires_at": expires_at,
            "updated_at": now,
        }
        if refresh_token:
            payload["refresh_token_encrypted"] = self._require_encryptor().encrypt(refresh_token)

        resp = await self._client.request(
            "POST",
            "/rest/v1/oauth_connections",
            use_service_role=True,
            params={"on_conflict": "owner_id,provider"},
            json_body=payload,
            extra_headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
        )
        if resp.status_code not in (200, 201, 204):
            raise ExternalServiceError(
                "Supabase", f"Failed to persist OAuth connection ({resp.status_code})"
            )

    async def delete_google_connection(self, owner_id: UUID) -> None:
        resp = await self._client.request(
            "DELETE",
            "/rest/v1/oauth_connections",
            use_service_role=True,
            params={"owner_id": f"eq.{owner_id}", "provider": "eq.google"},
        )
        if resp.status_code not in (200, 204):
            raise ExternalServiceError(
                "Supabase", f"Failed to delete OAuth connection ({resp.status_code})"
            )

    async def update_integration_status(
        self,
        owner_id: UUID,
        *,
        connected: bool,
        account_label: str | None,
        scopes: list[str],
        last_error: str | None = None,
    ) -> None:
        now = datetime.now(UTC).isoformat()
        for provider in ("google_calendar", "gmail"):
            resp = await self._client.request(
                "POST",
                "/rest/v1/integration_status",
                use_service_role=True,
                params={"on_conflict": "owner_id,provider"},
                json_body={
                    "owner_id": str(owner_id),
                    "provider": provider,
                    "connected": connected,
                    "account_label": account_label,
                    "scopes": scopes,
                    "last_checked_at": now,
                    "last_error": last_error,
                    "updated_at": now,
                },
                extra_headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
            )
            if resp.status_code not in (200, 201, 204):
                raise ExternalServiceError(
                    "Supabase", f"Failed to update integration status ({resp.status_code})"
                )

    async def get_integration_status(
        self, owner_id: UUID, provider: str = "google_calendar"
    ) -> dict[str, Any] | None:
        resp = await self._client.request(
            "GET",
            "/rest/v1/integration_status",
            use_service_role=True,
            params={
                "select": "provider,connected,account_label,scopes,last_checked_at,last_error",
                "owner_id": f"eq.{owner_id}",
                "provider": f"eq.{provider}",
                "limit": "1",
            },
        )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to fetch integration status ({resp.status_code})"
            )
        rows: list[dict[str, Any]] = resp.json()
        return rows[0] if rows else None


class CalendarEventRepository(Protocol):
    async def list_for_user(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        include_cancelled: bool = False,
    ) -> list[CalendarEventRecord]: ...

    async def get_by_id_for_user(
        self,
        event_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CalendarEventRecord: ...

    async def create_for_user(
        self,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CalendarEventRecord: ...

    async def update_for_user(
        self,
        event_id: UUID,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CalendarEventRecord: ...

    async def delete_for_user(
        self,
        event_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> None: ...

    async def upsert_google_event_for_user(
        self,
        external_event_id: str,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CalendarEventRecord: ...


class SupabaseCalendarEventRepository:
    """RLS-scoped repository for public.calendar_events."""

    def __init__(self, client: SupabaseClient) -> None:
        self._client = client

    async def list_for_user(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        include_cancelled: bool = False,
    ) -> list[CalendarEventRecord]:
        params: dict[str, str] = {
            "select": CALENDAR_EVENT_SELECT,
            "owner_id": f"eq.{user.user_id}",
            "order": "start_at.asc",
        }
        if not include_cancelled:
            params["status"] = "neq.cancelled"

        resp = await self._client.request(
            "GET",
            "/rest/v1/calendar_events",
            user_jwt=user_jwt,
            params=params,
        )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to list calendar events ({resp.status_code})"
            )
        rows: list[dict[str, Any]] = resp.json()
        records = [CalendarEventRecord.model_validate(row) for row in rows]
        for rec in records:
            enforce_resource_ownership(rec.owner_id, user, resource_name="calendar_event")
        return records

    async def get_by_id_for_user(
        self,
        event_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CalendarEventRecord:
        resp = await self._client.request(
            "GET",
            "/rest/v1/calendar_events",
            user_jwt=user_jwt,
            params={
                "select": CALENDAR_EVENT_SELECT,
                "id": f"eq.{event_id}",
                "limit": "1",
            },
        )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to fetch calendar event ({resp.status_code})"
            )
        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise NotFoundError("Calendar event not found")
        record = CalendarEventRecord.model_validate(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="calendar_event")
        return record

    async def create_for_user(
        self,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CalendarEventRecord:
        if not user_jwt:
            # Server-side caller: auth.uid() is empty under the service role.
            payload = {"owner_id": str(user.user_id), **payload}
        resp = await self._client.request(
            "POST",
            "/rest/v1/calendar_events",
            user_jwt=user_jwt,
            params={"select": CALENDAR_EVENT_SELECT},
            json_body=payload,
            extra_headers={"Prefer": "return=representation"},
        )
        if resp.status_code not in (200, 201):
            raise ExternalServiceError(
                "Supabase", f"Failed to create calendar event ({resp.status_code})"
            )
        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise ExternalServiceError("Supabase", "Created calendar event not returned")
        record = CalendarEventRecord.model_validate(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="calendar_event")
        return record

    async def update_for_user(
        self,
        event_id: UUID,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CalendarEventRecord:
        await self.get_by_id_for_user(event_id, user, user_jwt)
        resp = await self._client.request(
            "PATCH",
            "/rest/v1/calendar_events",
            user_jwt=user_jwt,
            params={
                "id": f"eq.{event_id}",
                "owner_id": f"eq.{user.user_id}",
                "select": CALENDAR_EVENT_SELECT,
            },
            json_body=payload,
            extra_headers={"Prefer": "return=representation"},
        )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to update calendar event ({resp.status_code})"
            )
        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise NotFoundError("Calendar event not found")
        record = CalendarEventRecord.model_validate(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="calendar_event")
        return record

    async def delete_for_user(
        self,
        event_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> None:
        await self.get_by_id_for_user(event_id, user, user_jwt)
        resp = await self._client.request(
            "DELETE",
            "/rest/v1/calendar_events",
            user_jwt=user_jwt,
            params={"id": f"eq.{event_id}", "owner_id": f"eq.{user.user_id}"},
        )
        if resp.status_code not in (200, 204):
            raise ExternalServiceError(
                "Supabase", f"Failed to delete calendar event ({resp.status_code})"
            )

    async def upsert_google_event_for_user(
        self,
        external_event_id: str,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CalendarEventRecord:
        existing_resp = await self._client.request(
            "GET",
            "/rest/v1/calendar_events",
            user_jwt=user_jwt,
            params={
                "select": "id",
                "owner_id": f"eq.{user.user_id}",
                "external_event_id": f"eq.{external_event_id}",
                "limit": "1",
            },
        )
        if existing_resp.status_code == 200:
            existing_rows: list[dict[str, Any]] = existing_resp.json()
            if existing_rows:
                event_id = UUID(str(existing_rows[0]["id"]))
                return await self.update_for_user(event_id, payload, user, user_jwt)
        return await self.create_for_user(
            {"external_event_id": external_event_id, **payload}, user, user_jwt
        )
