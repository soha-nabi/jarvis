from typing import Any, Protocol
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.authorization import enforce_resource_ownership
from app.core.exceptions import ExternalServiceError, NotFoundError
from app.core.security import AuthenticatedUser
from app.integrations.supabase_client import SupabaseClient
from app.schemas.tasks import TaskFollowUpMetadata

COMMITMENT_SELECT = (
    "id,owner_id,title,details,status,priority,due_at,source,completed_at,created_at,updated_at"
)
FOLLOWUP_SELECT = "id,commitment_id,template_name,channel,scheduled_for,status,payload"


class CommitmentRecord(BaseModel):
    id: UUID
    owner_id: UUID
    title: str
    details: str | None = None
    status: str
    priority: str
    due_at: str | None = None
    source: str
    completed_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    follow_ups: list[TaskFollowUpMetadata] = Field(default_factory=list)


class CommitmentRepository(Protocol):
    async def list_for_user(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        status: str | None = None,
        priority: str | None = None,
        include_followups: bool = False,
    ) -> list[CommitmentRecord]: ...

    async def get_by_id_for_user(
        self,
        commitment_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        include_followups: bool = False,
    ) -> CommitmentRecord: ...

    async def create_for_user(
        self,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CommitmentRecord: ...

    async def update_for_user(
        self,
        commitment_id: UUID,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CommitmentRecord: ...

    async def delete_for_user(
        self,
        commitment_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> None: ...

    async def create_followup_for_commitment(
        self,
        commitment_id: UUID,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> TaskFollowUpMetadata: ...


class SupabaseCommitmentRepository:
    """RLS-scoped repository for personal_commitments with explicit ownership enforcement."""

    def __init__(self, client: SupabaseClient) -> None:
        self._client = client

    async def _fetch_followups_map(
        self,
        commitment_ids: list[UUID],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> dict[UUID, list[TaskFollowUpMetadata]]:
        if not commitment_ids:
            return {}
        ids_csv = ",".join(str(cid) for cid in commitment_ids)
        resp = await self._client.request(
            "GET",
            "/rest/v1/scheduled_followups",
            user_jwt=user_jwt,
            params={
                "select": f"{FOLLOWUP_SELECT},owner_id",
                "commitment_id": f"in.({ids_csv})",
                "owner_id": f"eq.{user.user_id}",
                "order": "scheduled_for.asc",
            },
        )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to list follow-ups ({resp.status_code})"
            )

        grouped: dict[UUID, list[TaskFollowUpMetadata]] = {}
        rows: list[dict[str, Any]] = resp.json()
        for row in rows:
            owner_raw = row.get("owner_id")
            if owner_raw is not None:
                enforce_resource_ownership(
                    UUID(str(owner_raw)), user, resource_name="follow_up"
                )
            item = TaskFollowUpMetadata.model_validate(row)
            if item.commitment_id is not None:
                grouped.setdefault(item.commitment_id, []).append(item)
        return grouped

    async def list_for_user(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        status: str | None = None,
        priority: str | None = None,
        include_followups: bool = False,
    ) -> list[CommitmentRecord]:
        params: dict[str, str] = {
            "select": COMMITMENT_SELECT,
            "owner_id": f"eq.{user.user_id}",
            "order": "created_at.desc",
        }
        if status is not None:
            params["status"] = f"eq.{status}"
        if priority is not None:
            params["priority"] = f"eq.{priority}"

        resp = await self._client.request(
            "GET",
            "/rest/v1/personal_commitments",
            user_jwt=user_jwt,
            params=params,
        )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to list commitments ({resp.status_code})"
            )

        rows: list[dict[str, Any]] = resp.json()
        records = [CommitmentRecord.model_validate(row) for row in rows]
        for rec in records:
            enforce_resource_ownership(rec.owner_id, user, resource_name="commitment")

        if include_followups and records:
            followups_map = await self._fetch_followups_map(
                [rec.id for rec in records], user, user_jwt
            )
            for rec in records:
                rec.follow_ups = followups_map.get(rec.id, [])

        return records

    async def get_by_id_for_user(
        self,
        commitment_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        include_followups: bool = False,
    ) -> CommitmentRecord:
        resp = await self._client.request(
            "GET",
            "/rest/v1/personal_commitments",
            user_jwt=user_jwt,
            params={
                "select": COMMITMENT_SELECT,
                "id": f"eq.{commitment_id}",
                "limit": "1",
            },
        )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to fetch commitment ({resp.status_code})"
            )

        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise NotFoundError("Commitment not found")

        record = CommitmentRecord.model_validate(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="commitment")

        if include_followups:
            followups_map = await self._fetch_followups_map([record.id], user, user_jwt)
            record.follow_ups = followups_map.get(record.id, [])

        return record

    async def create_for_user(
        self,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CommitmentRecord:
        if not user_jwt:
            # Server-side caller (Kipps webhook, n8n action): auth.uid() is empty
            # under the service role, so set the owner explicitly.
            payload = {"owner_id": str(user.user_id), **payload}
        resp = await self._client.request(
            "POST",
            "/rest/v1/personal_commitments",
            user_jwt=user_jwt,
            params={"select": COMMITMENT_SELECT},
            json_body=payload,
            extra_headers={"Prefer": "return=representation"},
        )
        if resp.status_code not in (200, 201):
            raise ExternalServiceError(
                "Supabase", f"Failed to create commitment ({resp.status_code})"
            )

        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise ExternalServiceError("Supabase", "Created commitment not returned")

        record = CommitmentRecord.model_validate(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="commitment")
        return record

    async def update_for_user(
        self,
        commitment_id: UUID,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CommitmentRecord:
        await self.get_by_id_for_user(commitment_id, user, user_jwt)
        resp = await self._client.request(
            "PATCH",
            "/rest/v1/personal_commitments",
            user_jwt=user_jwt,
            params={
                "id": f"eq.{commitment_id}",
                "owner_id": f"eq.{user.user_id}",
                "select": COMMITMENT_SELECT,
            },
            json_body=payload,
            extra_headers={"Prefer": "return=representation"},
        )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to update commitment ({resp.status_code})"
            )

        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise NotFoundError("Commitment not found")

        record = CommitmentRecord.model_validate(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="commitment")
        return record

    async def delete_for_user(
        self,
        commitment_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> None:
        await self.get_by_id_for_user(commitment_id, user, user_jwt)
        resp = await self._client.request(
            "DELETE",
            "/rest/v1/personal_commitments",
            user_jwt=user_jwt,
            params={"id": f"eq.{commitment_id}", "owner_id": f"eq.{user.user_id}"},
        )
        if resp.status_code not in (200, 204):
            raise ExternalServiceError(
                "Supabase", f"Failed to delete commitment ({resp.status_code})"
            )

    async def create_followup_for_commitment(
        self,
        commitment_id: UUID,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> TaskFollowUpMetadata:
        body = {"owner_id": str(user.user_id), "commitment_id": str(commitment_id), **payload}
        resp = await self._client.request(
            "POST",
            "/rest/v1/scheduled_followups",
            use_service_role=True,
            params={"select": f"{FOLLOWUP_SELECT},owner_id"},
            json_body=body,
            extra_headers={"Prefer": "return=representation"},
        )
        if resp.status_code not in (200, 201):
            raise ExternalServiceError(
                "Supabase", f"Failed to create follow-up ({resp.status_code})"
            )

        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise ExternalServiceError("Supabase", "Created follow-up not returned")

        row = rows[0]
        owner_raw = row.get("owner_id")
        if owner_raw is not None:
            enforce_resource_ownership(
                UUID(str(owner_raw)), user, resource_name="follow_up"
            )
        return TaskFollowUpMetadata.model_validate(row)


class UserProfileResponse(BaseModel):
    user_id: UUID
    email: str | None = None
    role: str
    roles: list[str] = Field(default_factory=list)
    aal: str | None = None
