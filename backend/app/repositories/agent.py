from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID, uuid4

from app.core.authorization import enforce_resource_ownership
from app.core.exceptions import ExternalServiceError, NotFoundError
from app.core.security import AuthenticatedUser
from app.integrations.supabase_client import SupabaseClient
from app.observability.logger import get_logger
from app.schemas.agent import (
    AgentExecutionRecord,
    AgentSessionMessage,
    AgentSessionRecord,
)
from app.schemas.email import ApprovalRequestRecord

APPROVAL_SELECT = (
    "id,owner_id,action_type,title,summary,payload,status,result,"
    "error_message,decided_at,executed_at"
)


class AgentRepository(Protocol):
    async def get_or_create_session(
        self,
        session_id: UUID | None,
        user: AuthenticatedUser,
        *,
        timezone: str,
    ) -> AgentSessionRecord: ...

    async def list_sessions_for_user(self, user: AuthenticatedUser) -> list[AgentSessionRecord]: ...

    async def get_session_for_user(
        self, session_id: UUID, user: AuthenticatedUser
    ) -> AgentSessionRecord: ...

    async def append_session_turn(
        self,
        session_id: UUID,
        user: AuthenticatedUser,
        *,
        user_message: str,
        assistant_reply: str,
        execution_id: UUID,
    ) -> AgentSessionRecord: ...

    async def save_execution(self, record: AgentExecutionRecord) -> None: ...

    async def get_execution_for_user(
        self, execution_id: UUID, user: AuthenticatedUser
    ) -> AgentExecutionRecord: ...

    async def create_approval_for_user(
        self,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> ApprovalRequestRecord: ...

    async def list_pending_approvals_for_user(
        self, user: AuthenticatedUser, user_jwt: str
    ) -> list[ApprovalRequestRecord]: ...

    async def get_approval_for_user(
        self, approval_id: UUID, user: AuthenticatedUser, user_jwt: str
    ) -> ApprovalRequestRecord: ...

    async def update_approval_for_user(
        self,
        approval_id: UUID,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> ApprovalRequestRecord: ...

    async def log_activity_for_user(
        self,
        title: str,
        details: str,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> None: ...


class SupabaseAgentRepository:
    """Persists approvals and audit activity in Supabase, with owner-isolated session state."""

    def __init__(self, client: SupabaseClient) -> None:
        self._client = client
        self._sessions: dict[UUID, AgentSessionRecord] = {}
        self._executions: dict[UUID, AgentExecutionRecord] = {}

    async def get_or_create_session(
        self,
        session_id: UUID | None,
        user: AuthenticatedUser,
        *,
        timezone: str,
    ) -> AgentSessionRecord:
        if session_id is not None and session_id in self._sessions:
            rec = self._sessions[session_id]
            enforce_resource_ownership(rec.owner_id, user, resource_name="agent_session")
            return rec.model_copy(deep=True)

        now = datetime.now(UTC).isoformat()
        new_id = session_id or uuid4()
        rec = AgentSessionRecord(
            session_id=new_id,
            owner_id=user.user_id,
            timezone=timezone,
            messages=[],
            created_at=now,
            updated_at=now,
        )
        self._sessions[new_id] = rec
        return rec.model_copy(deep=True)

    async def list_sessions_for_user(self, user: AuthenticatedUser) -> list[AgentSessionRecord]:
        return [
            s.model_copy(deep=True) for s in self._sessions.values() if s.owner_id == user.user_id
        ]

    async def get_session_for_user(
        self, session_id: UUID, user: AuthenticatedUser
    ) -> AgentSessionRecord:
        rec = self._sessions.get(session_id)
        if rec is None:
            raise NotFoundError("Agent session not found")
        enforce_resource_ownership(rec.owner_id, user, resource_name="agent_session")
        return rec.model_copy(deep=True)

    async def append_session_turn(
        self,
        session_id: UUID,
        user: AuthenticatedUser,
        *,
        user_message: str,
        assistant_reply: str,
        execution_id: UUID,
    ) -> AgentSessionRecord:
        rec = await self.get_session_for_user(session_id, user)
        now = datetime.now(UTC).isoformat()
        messages = list(rec.messages) + [
            AgentSessionMessage(role="user", content=user_message, timestamp=now),
            AgentSessionMessage(role="assistant", content=assistant_reply, timestamp=now),
        ]
        updated = rec.model_copy(
            update={
                "messages": messages[-20:],
                "last_execution_id": execution_id,
                "updated_at": now,
            }
        )
        self._sessions[session_id] = updated
        return updated.model_copy(deep=True)

    async def save_execution(self, record: AgentExecutionRecord) -> None:
        self._executions[record.execution_id] = record.model_copy(deep=True)

    async def get_execution_for_user(
        self, execution_id: UUID, user: AuthenticatedUser
    ) -> AgentExecutionRecord:
        rec = self._executions.get(execution_id)
        if rec is None:
            raise NotFoundError("Agent execution not found")
        enforce_resource_ownership(rec.owner_id, user, resource_name="agent_execution")
        return rec.model_copy(deep=True)

    async def create_approval_for_user(
        self,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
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

    async def list_pending_approvals_for_user(
        self, user: AuthenticatedUser, user_jwt: str
    ) -> list[ApprovalRequestRecord]:
        resp = await self._client.request(
            "GET",
            "/rest/v1/approval_requests",
            user_jwt=user_jwt,
            params={
                "select": APPROVAL_SELECT,
                "owner_id": f"eq.{user.user_id}",
                "status": "eq.pending",
                "order": "created_at.desc",
            },
        )
        if resp.status_code != 200:
            raise ExternalServiceError("Supabase", f"Failed to list approvals ({resp.status_code})")
        rows: list[dict[str, Any]] = resp.json()
        records = [ApprovalRequestRecord.model_validate(row) for row in rows]
        for rec in records:
            enforce_resource_ownership(rec.owner_id, user, resource_name="approval_request")
        return records

    async def get_approval_for_user(
        self, approval_id: UUID, user: AuthenticatedUser, user_jwt: str
    ) -> ApprovalRequestRecord:
        resp = await self._client.request(
            "GET",
            "/rest/v1/approval_requests",
            user_jwt=user_jwt,
            params={"select": APPROVAL_SELECT, "id": f"eq.{approval_id}", "limit": "1"},
        )
        if resp.status_code != 200:
            raise ExternalServiceError("Supabase", f"Failed to fetch approval ({resp.status_code})")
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
        await self.get_approval_for_user(approval_id, user, user_jwt)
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
                "Supabase", f"Failed to update approval ({resp.status_code})"
            )
        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise NotFoundError("Approval request not found")
        record = ApprovalRequestRecord.model_validate(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="approval_request")
        return record

    async def log_activity_for_user(
        self,
        title: str,
        details: str,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> None:
        try:
            await self._client.request(
                "POST",
                "/rest/v1/personal_activity",
                user_jwt=user_jwt,
                json_body={
                    "category": "automation",
                    "title": title[:200],
                    "details": details[:500],
                },
            )
        except Exception:
            get_logger("app.repositories.agent").warning("agent_activity_log_failed")
