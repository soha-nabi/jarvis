from typing import Any, Protocol
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.authorization import enforce_resource_ownership
from app.core.exceptions import ExternalServiceError, NotFoundError
from app.core.security import AuthenticatedUser
from app.integrations.supabase_client import SupabaseClient


class CommitmentRecord(BaseModel):
    id: UUID
    owner_id: UUID
    title: str
    details: str | None = None
    status: str
    priority: str
    due_at: str | None = None
    source: str


class CommitmentRepository(Protocol):
    async def list_for_user(
        self, user: AuthenticatedUser, user_jwt: str
    ) -> list[CommitmentRecord]: ...

    async def get_by_id_for_user(
        self, commitment_id: UUID, user: AuthenticatedUser, user_jwt: str
    ) -> CommitmentRecord: ...


class SupabaseCommitmentRepository:
    """RLS-scoped repository for personal_commitments with explicit ownership enforcement."""

    def __init__(self, client: SupabaseClient) -> None:
        self._client = client

    async def list_for_user(
        self, user: AuthenticatedUser, user_jwt: str
    ) -> list[CommitmentRecord]:
        resp = await self._client.request(
            "GET",
            "/rest/v1/personal_commitments",
            user_jwt=user_jwt,
            params={
                "select": "id,owner_id,title,details,status,priority,due_at,source",
                "owner_id": f"eq.{user.user_id}",
                "order": "created_at.desc",
            },
        )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to list commitments ({resp.status_code})"
            )

        rows: list[dict[str, Any]] = resp.json()
        records = [CommitmentRecord.model_validate(row) for row in rows]
        for rec in records:
            enforce_resource_ownership(rec.owner_id, user, resource_name="commitment")
        return records

    async def get_by_id_for_user(
        self, commitment_id: UUID, user: AuthenticatedUser, user_jwt: str
    ) -> CommitmentRecord:
        resp = await self._client.request(
            "GET",
            "/rest/v1/personal_commitments",
            user_jwt=user_jwt,
            params={
                "select": "id,owner_id,title,details,status,priority,due_at,source",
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
        return record


class UserProfileResponse(BaseModel):
    user_id: UUID
    email: str | None = None
    role: str
    roles: list[str] = Field(default_factory=list)
    aal: str | None = None
