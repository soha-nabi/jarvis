from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from uuid import UUID

from app.core.authorization import enforce_resource_ownership
from app.core.exceptions import ExternalServiceError
from app.core.security import AuthenticatedUser
from app.integrations.supabase_client import SupabaseClient
from app.schemas.kipps_n8n import ScheduledFollowupRecord

FOLLOWUP_SELECT = (
    "id,owner_id,commitment_id,template_name,template_approval_status,"
    "channel,scheduled_for,payload,status,attempts,last_error,sent_at"
)


class KippsN8nRepository(Protocol):
    async def upsert_pending_whatsapp_link(
        self, owner_id: UUID, code: str, expires_at: str, user_jwt: str
    ) -> dict[str, Any]: ...

    async def revoke_whatsapp_link(self, owner_id: UUID, user_jwt: str) -> None: ...

    async def get_whatsapp_link_for_user(
        self, owner_id: UUID, user_jwt: str | None = None
    ) -> dict[str, Any] | None: ...

    async def find_pending_link_by_code(self, code: str) -> dict[str, Any] | None: ...

    async def mark_link_verified(
        self, link_id: UUID, phone_e164: str, display_name: str | None
    ) -> None: ...

    async def find_verified_owner_by_phone(self, phone_e164: str) -> UUID | None: ...

    async def upsert_kipps_contact(
        self, owner_id: UUID, payload: dict[str, Any]
    ) -> dict[str, Any]: ...

    async def get_kipps_contact_for_user(
        self, owner_id: UUID, user_jwt: str | None = None
    ) -> dict[str, Any] | None: ...

    async def update_integration_status(
        self, owner_id: UUID, provider: str, connected: bool, label: str | None, error: str | None
    ) -> None: ...

    async def list_followups_for_user(
        self, owner_id: UUID, user_jwt: str
    ) -> list[ScheduledFollowupRecord]: ...

    async def create_followup_for_user(
        self, payload: dict[str, Any], owner_id: UUID, user_jwt: str | None = None
    ) -> ScheduledFollowupRecord: ...

    async def list_due_followups(
        self, now_iso: str, *, owner_id: UUID | None = None
    ) -> list[ScheduledFollowupRecord]: ...

    async def update_followup(
        self, followup_id: UUID, payload: dict[str, Any]
    ) -> None: ...

    async def list_overdue_commitments(
        self, now_iso: str, *, owner_id: UUID | None = None
    ) -> list[dict[str, Any]]: ...

    async def list_active_verified_owners(self) -> list[UUID]: ...


class SupabaseKippsN8nRepository:
    """Repository for whatsapp_links, kipps_contacts, and scheduled_followups."""

    def __init__(self, client: SupabaseClient) -> None:
        self._client = client

    async def upsert_pending_whatsapp_link(
        self, owner_id: UUID, code: str, expires_at: str, user_jwt: str
    ) -> dict[str, Any]:
        # Link writes are server-only. The service derives owner_id from get_current_user.
        resp = await self._client.request(
            "POST",
            "/rest/v1/whatsapp_links",
            use_service_role=True,
            params={"on_conflict": "owner_id", "select": "*"},
            json_body={
                "owner_id": str(owner_id),
                "verification_code": code,
                "code_expires_at": expires_at,
                "status": "pending",
                "updated_at": datetime.now(UTC).isoformat(),
            },
            extra_headers={"Prefer": "resolution=merge-duplicates,return=representation"},
        )
        if resp.status_code not in (200, 201):
            raise ExternalServiceError(
                "Supabase", f"Failed to save WhatsApp link ({resp.status_code})"
            )
        rows: list[dict[str, Any]] = resp.json()
        return rows[0] if rows else {"verification_code": code, "status": "pending"}

    async def revoke_whatsapp_link(self, owner_id: UUID, user_jwt: str) -> None:
        resp = await self._client.request(
            "PATCH",
            "/rest/v1/whatsapp_links",
            use_service_role=True,
            params={"owner_id": f"eq.{owner_id}"},
            json_body={
                "status": "revoked",
                "verification_code": None,
                "code_expires_at": None,
                "updated_at": datetime.now(UTC).isoformat(),
            },
        )
        if resp.status_code not in (200, 204):
            raise ExternalServiceError("Supabase", f"Failed to revoke link ({resp.status_code})")

    async def get_whatsapp_link_for_user(
        self, owner_id: UUID, user_jwt: str | None = None
    ) -> dict[str, Any] | None:
        resp = await self._client.request(
            "GET",
            "/rest/v1/whatsapp_links",
            user_jwt=user_jwt,
            use_service_role=user_jwt is None,
            params={"select": "*", "owner_id": f"eq.{owner_id}", "limit": "1"},
        )
        if resp.status_code != 200:
            return None
        rows: list[dict[str, Any]] = resp.json()
        return rows[0] if rows else None

    async def find_pending_link_by_code(self, code: str) -> dict[str, Any] | None:
        resp = await self._client.request(
            "GET",
            "/rest/v1/whatsapp_links",
            use_service_role=True,
            params={
                "select": "*",
                "verification_code": f"eq.{code}",
                "status": "eq.pending",
                "limit": "1",
            },
        )
        if resp.status_code != 200:
            return None
        rows: list[dict[str, Any]] = resp.json()
        return rows[0] if rows else None

    async def mark_link_verified(
        self, link_id: UUID, phone_e164: str, display_name: str | None
    ) -> None:
        now = datetime.now(UTC).isoformat()
        await self._client.request(
            "PATCH",
            "/rest/v1/whatsapp_links",
            use_service_role=True,
            params={"id": f"eq.{link_id}"},
            json_body={
                "phone_e164": phone_e164,
                "display_name": display_name,
                "status": "verified",
                "verification_code": None,
                "code_expires_at": None,
                "verified_at": now,
                "last_inbound_at": now,
                "updated_at": now,
            },
        )

    async def find_verified_owner_by_phone(self, phone_e164: str) -> UUID | None:
        resp = await self._client.request(
            "GET",
            "/rest/v1/whatsapp_links",
            use_service_role=True,
            params={
                "select": "owner_id",
                "phone_e164": f"eq.{phone_e164}",
                "status": "eq.verified",
                "limit": "1",
            },
        )
        if resp.status_code != 200:
            return None
        rows: list[dict[str, Any]] = resp.json()
        return UUID(str(rows[0]["owner_id"])) if rows else None

    async def upsert_kipps_contact(
        self, owner_id: UUID, payload: dict[str, Any]
    ) -> dict[str, Any]:
        now = datetime.now(UTC).isoformat()
        resp = await self._client.request(
            "POST",
            "/rest/v1/kipps_contacts",
            use_service_role=True,
            params={"on_conflict": "owner_id", "select": "*"},
            json_body={"owner_id": str(owner_id), "updated_at": now, **payload},
            extra_headers={"Prefer": "resolution=merge-duplicates,return=representation"},
        )
        if resp.status_code not in (200, 201):
            raise ExternalServiceError(
                "Supabase", f"Failed to upsert Kipps contact ({resp.status_code})"
            )
        rows: list[dict[str, Any]] = resp.json()
        return rows[0] if rows else payload

    async def get_kipps_contact_for_user(
        self, owner_id: UUID, user_jwt: str | None = None
    ) -> dict[str, Any] | None:
        resp = await self._client.request(
            "GET",
            "/rest/v1/kipps_contacts",
            user_jwt=user_jwt,
            use_service_role=user_jwt is None,
            params={"select": "*", "owner_id": f"eq.{owner_id}", "limit": "1"},
        )
        if resp.status_code != 200:
            return None
        rows: list[dict[str, Any]] = resp.json()
        return rows[0] if rows else None

    async def update_integration_status(
        self, owner_id: UUID, provider: str, connected: bool, label: str | None, error: str | None
    ) -> None:
        now = datetime.now(UTC).isoformat()
        await self._client.request(
            "POST",
            "/rest/v1/integration_status",
            use_service_role=True,
            params={"on_conflict": "owner_id,provider"},
            json_body={
                "owner_id": str(owner_id),
                "provider": provider,
                "connected": connected,
                "account_label": label,
                "last_checked_at": now,
                "last_error": error,
                "updated_at": now,
            },
            extra_headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
        )

    async def list_followups_for_user(
        self, owner_id: UUID, user_jwt: str
    ) -> list[ScheduledFollowupRecord]:
        resp = await self._client.request(
            "GET",
            "/rest/v1/scheduled_followups",
            user_jwt=user_jwt,
            params={
                "select": FOLLOWUP_SELECT,
                "owner_id": f"eq.{owner_id}",
                "order": "scheduled_for.asc",
            },
        )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to list follow-ups ({resp.status_code})"
            )
        rows: list[dict[str, Any]] = resp.json()
        user_stub = AuthenticatedUser(user_id=owner_id, role="authenticated")
        items = [ScheduledFollowupRecord.model_validate(r) for r in rows]
        for item in items:
            enforce_resource_ownership(item.owner_id, user_stub, resource_name="follow_up")
        return items

    async def create_followup_for_user(
        self, payload: dict[str, Any], owner_id: UUID, user_jwt: str | None = None
    ) -> ScheduledFollowupRecord:
        resp = await self._client.request(
            "POST",
            "/rest/v1/scheduled_followups",
            user_jwt=user_jwt,
            use_service_role=user_jwt is None,
            params={"select": FOLLOWUP_SELECT},
            json_body={"owner_id": str(owner_id), **payload},
            extra_headers={"Prefer": "return=representation"},
        )
        if resp.status_code not in (200, 201):
            raise ExternalServiceError(
                "Supabase", f"Failed to schedule follow-up ({resp.status_code})"
            )
        rows: list[dict[str, Any]] = resp.json()
        return ScheduledFollowupRecord.model_validate(rows[0])

    async def list_due_followups(
        self, now_iso: str, *, owner_id: UUID | None = None
    ) -> list[ScheduledFollowupRecord]:
        params: dict[str, str] = {
            "select": FOLLOWUP_SELECT,
            "status": "in.(scheduled,awaiting_webhook_config)",
            "scheduled_for": f"lte.{now_iso}",
            "order": "scheduled_for.asc",
            "limit": "50",
        }
        if owner_id is not None:
            params["owner_id"] = f"eq.{owner_id}"
        resp = await self._client.request(
            "GET",
            "/rest/v1/scheduled_followups",
            use_service_role=True,
            params=params,
        )
        if resp.status_code != 200:
            return []
        return [ScheduledFollowupRecord.model_validate(r) for r in resp.json()]

    async def update_followup(self, followup_id: UUID, payload: dict[str, Any]) -> None:
        await self._client.request(
            "PATCH",
            "/rest/v1/scheduled_followups",
            use_service_role=True,
            params={"id": f"eq.{followup_id}"},
            json_body={"updated_at": datetime.now(UTC).isoformat(), **payload},
        )

    async def list_overdue_commitments(
        self, now_iso: str, *, owner_id: UUID | None = None
    ) -> list[dict[str, Any]]:
        cutoff = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
        params: dict[str, str] = {
            "select": "id,owner_id,title,due_at,status",
            "status": "neq.completed",
            "due_at": f"lte.{cutoff}",
            "limit": "25",
        }
        if owner_id is not None:
            params["owner_id"] = f"eq.{owner_id}"
        resp = await self._client.request(
            "GET",
            "/rest/v1/personal_commitments",
            use_service_role=True,
            params=params,
        )
        if resp.status_code != 200:
            return []
        return list(resp.json())

    async def list_active_verified_owners(self) -> list[UUID]:
        resp = await self._client.request(
            "GET",
            "/rest/v1/whatsapp_links",
            use_service_role=True,
            params={"select": "owner_id", "status": "eq.verified", "limit": "100"},
        )
        if resp.status_code != 200:
            return []
        return [UUID(str(r["owner_id"])) for r in resp.json() if r.get("owner_id")]
