from typing import Any, Protocol
from uuid import UUID

from app.core.authorization import enforce_resource_ownership
from app.core.exceptions import ExternalServiceError, NotFoundError
from app.core.security import AuthenticatedUser
from app.integrations.supabase_client import SupabaseClient
from app.schemas.email import ApprovalRequestRecord, EmailDraftRecord

DRAFT_SELECT = (
    "id,owner_id,external_draft_id,external_message_id,to_email,subject,"
    "body,status,approval_id,created_at,updated_at"
)
APPROVAL_SELECT = (
    "id,owner_id,action_type,title,summary,payload,status,result,"
    "error_message,decided_at,executed_at"
)


class EmailRepository(Protocol):
    async def list_drafts_for_user(
        self, user: AuthenticatedUser, user_jwt: str
    ) -> list[EmailDraftRecord]: ...

    async def get_draft_by_id_for_user(
        self, draft_id: UUID, user: AuthenticatedUser, user_jwt: str
    ) -> EmailDraftRecord: ...

    async def create_draft_for_user(
        self, payload: dict[str, Any], user: AuthenticatedUser, user_jwt: str
    ) -> EmailDraftRecord: ...

    async def update_draft_for_user(
        self, draft_id: UUID, payload: dict[str, Any], user: AuthenticatedUser, user_jwt: str
    ) -> EmailDraftRecord: ...

    async def create_approval_for_user(
        self, payload: dict[str, Any], user: AuthenticatedUser, user_jwt: str
    ) -> ApprovalRequestRecord: ...

    async def get_approval_by_id_for_user(
        self, approval_id: UUID, user: AuthenticatedUser, user_jwt: str
    ) -> ApprovalRequestRecord: ...

    async def update_approval_for_user(
        self,
        approval_id: UUID,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> ApprovalRequestRecord: ...


class SupabaseEmailRepository:
    """RLS-scoped repository for email_drafts and approval_requests."""

    def __init__(self, client: SupabaseClient) -> None:
        self._client = client

    async def list_drafts_for_user(
        self, user: AuthenticatedUser, user_jwt: str
    ) -> list[EmailDraftRecord]:
        resp = await self._client.request(
            "GET",
            "/rest/v1/email_drafts",
            user_jwt=user_jwt,
            params={
                "select": DRAFT_SELECT,
                "owner_id": f"eq.{user.user_id}",
                "order": "created_at.desc",
            },
        )
        if resp.status_code != 200:
            raise ExternalServiceError("Supabase", f"Failed to list drafts ({resp.status_code})")
        rows: list[dict[str, Any]] = resp.json()
        records = [EmailDraftRecord.model_validate(row) for row in rows]
        for rec in records:
            enforce_resource_ownership(rec.owner_id, user, resource_name="email_draft")
        return records

    async def get_draft_by_id_for_user(
        self, draft_id: UUID, user: AuthenticatedUser, user_jwt: str
    ) -> EmailDraftRecord:
        resp = await self._client.request(
            "GET",
            "/rest/v1/email_drafts",
            user_jwt=user_jwt,
            params={"select": DRAFT_SELECT, "id": f"eq.{draft_id}", "limit": "1"},
        )
        if resp.status_code != 200:
            raise ExternalServiceError("Supabase", f"Failed to fetch draft ({resp.status_code})")
        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise NotFoundError("Email draft not found")
        record = EmailDraftRecord.model_validate(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="email_draft")
        return record

    async def create_draft_for_user(
        self, payload: dict[str, Any], user: AuthenticatedUser, user_jwt: str
    ) -> EmailDraftRecord:
        resp = await self._client.request(
            "POST",
            "/rest/v1/email_drafts",
            use_service_role=True,
            params={"select": DRAFT_SELECT},
            json_body={"owner_id": str(user.user_id), **payload},
            extra_headers={"Prefer": "return=representation"},
        )
        if resp.status_code not in (200, 201):
            raise ExternalServiceError("Supabase", f"Failed to create draft ({resp.status_code})")
        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise ExternalServiceError("Supabase", "Created draft not returned")
        record = EmailDraftRecord.model_validate(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="email_draft")
        return record

    async def update_draft_for_user(
        self, draft_id: UUID, payload: dict[str, Any], user: AuthenticatedUser, user_jwt: str
    ) -> EmailDraftRecord:
        await self.get_draft_by_id_for_user(draft_id, user, user_jwt)
        resp = await self._client.request(
            "PATCH",
            "/rest/v1/email_drafts",
            use_service_role=True,
            params={
                "id": f"eq.{draft_id}",
                "owner_id": f"eq.{user.user_id}",
                "select": DRAFT_SELECT,
            },
            json_body=payload,
            extra_headers={"Prefer": "return=representation"},
        )
        if resp.status_code != 200:
            raise ExternalServiceError("Supabase", f"Failed to update draft ({resp.status_code})")
        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise NotFoundError("Email draft not found")
        record = EmailDraftRecord.model_validate(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="email_draft")
        return record

    async def create_approval_for_user(
        self, payload: dict[str, Any], user: AuthenticatedUser, user_jwt: str
    ) -> ApprovalRequestRecord:
        resp = await self._client.request(
            "POST",
            "/rest/v1/approval_requests",
            use_service_role=True,
            params={"select": APPROVAL_SELECT},
            json_body={"owner_id": str(user.user_id), **payload},
            extra_headers={"Prefer": "return=representation"},
        )
        if resp.status_code not in (200, 201):
            raise ExternalServiceError(
                "Supabase", f"Failed to create approval request ({resp.status_code})"
            )
        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise ExternalServiceError("Supabase", "Created approval request not returned")
        record = ApprovalRequestRecord.model_validate(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="approval_request")
        return record

    async def get_approval_by_id_for_user(
        self, approval_id: UUID, user: AuthenticatedUser, user_jwt: str
    ) -> ApprovalRequestRecord:
        resp = await self._client.request(
            "GET",
            "/rest/v1/approval_requests",
            user_jwt=user_jwt,
            params={"select": APPROVAL_SELECT, "id": f"eq.{approval_id}", "limit": "1"},
        )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to fetch approval request ({resp.status_code})"
            )
        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise NotFoundError("Approval request not found")
        record = ApprovalRequestRecord.model_validate(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="approval_request")
        return record

    async def update_approval_for_user(
        self,
        approval_id: UUID,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> ApprovalRequestRecord:
        await self.get_approval_by_id_for_user(approval_id, user, user_jwt)
        resp = await self._client.request(
            "PATCH",
            "/rest/v1/approval_requests",
            use_service_role=True,
            params={
                "id": f"eq.{approval_id}",
                "owner_id": f"eq.{user.user_id}",
                "select": APPROVAL_SELECT,
            },
            json_body=payload,
            extra_headers={"Prefer": "return=representation"},
        )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to update approval request ({resp.status_code})"
            )
        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise NotFoundError("Approval request not found")
        record = ApprovalRequestRecord.model_validate(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="approval_request")
        return record
