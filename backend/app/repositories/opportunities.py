from typing import Any, Protocol
from uuid import UUID

from app.core.authorization import enforce_resource_ownership
from app.core.exceptions import ExternalServiceError, NotFoundError
from app.core.security import AuthenticatedUser
from app.integrations.supabase_client import SupabaseClient
from app.schemas.web_intelligence import SavedOpportunityRecord

OPPORTUNITY_SELECT = (
    "id,owner_id,title,summary,url,source_provider,category,"
    "deadline_at,status,relevance_score,created_at,updated_at"
)


class OpportunityRepository(Protocol):
    async def list_for_user(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        category: str | None = None,
        status: str | None = None,
    ) -> list[SavedOpportunityRecord]: ...

    async def get_by_id_for_user(
        self,
        opportunity_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> SavedOpportunityRecord: ...

    async def create_for_user(
        self,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> SavedOpportunityRecord: ...

    async def update_for_user(
        self,
        opportunity_id: UUID,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> SavedOpportunityRecord: ...


class SupabaseOpportunityRepository:
    """RLS-scoped repository for public.opportunities."""

    def __init__(self, client: SupabaseClient) -> None:
        self._client = client

    async def list_for_user(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        category: str | None = None,
        status: str | None = None,
    ) -> list[SavedOpportunityRecord]:
        params: dict[str, str] = {
            "select": OPPORTUNITY_SELECT,
            "owner_id": f"eq.{user.user_id}",
            "order": "created_at.desc",
        }
        if category is not None:
            params["category"] = f"eq.{category}"
        if status is not None:
            params["status"] = f"eq.{status}"

        resp = await self._client.request(
            "GET",
            "/rest/v1/opportunities",
            user_jwt=user_jwt,
            params=params,
        )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to list opportunities ({resp.status_code})"
            )
        rows: list[dict[str, Any]] = resp.json()
        records = [SavedOpportunityRecord.model_validate(row) for row in rows]
        for rec in records:
            enforce_resource_ownership(rec.owner_id, user, resource_name="opportunity")
        return records

    async def get_by_id_for_user(
        self,
        opportunity_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> SavedOpportunityRecord:
        resp = await self._client.request(
            "GET",
            "/rest/v1/opportunities",
            user_jwt=user_jwt,
            params={"select": OPPORTUNITY_SELECT, "id": f"eq.{opportunity_id}", "limit": "1"},
        )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to fetch opportunity ({resp.status_code})"
            )
        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise NotFoundError("Opportunity not found")
        record = SavedOpportunityRecord.model_validate(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="opportunity")
        return record

    async def create_for_user(
        self,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> SavedOpportunityRecord:
        resp = await self._client.request(
            "POST",
            "/rest/v1/opportunities",
            user_jwt=user_jwt,
            params={"select": OPPORTUNITY_SELECT},
            json_body=payload,
            extra_headers={"Prefer": "return=representation"},
        )
        if resp.status_code not in (200, 201):
            raise ExternalServiceError(
                "Supabase", f"Failed to save opportunity ({resp.status_code})"
            )
        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise ExternalServiceError("Supabase", "Saved opportunity not returned")
        record = SavedOpportunityRecord.model_validate(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="opportunity")
        return record

    async def update_for_user(
        self,
        opportunity_id: UUID,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> SavedOpportunityRecord:
        await self.get_by_id_for_user(opportunity_id, user, user_jwt)
        resp = await self._client.request(
            "PATCH",
            "/rest/v1/opportunities",
            user_jwt=user_jwt,
            params={
                "id": f"eq.{opportunity_id}",
                "owner_id": f"eq.{user.user_id}",
                "select": OPPORTUNITY_SELECT,
            },
            json_body=payload,
            extra_headers={"Prefer": "return=representation"},
        )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to update opportunity ({resp.status_code})"
            )
        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise NotFoundError("Opportunity not found")
        record = SavedOpportunityRecord.model_validate(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="opportunity")
        return record
