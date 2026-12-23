from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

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

AGENT_SESSION_SELECT = "id,owner_id,title,timezone,messages,last_execution_id,created_at,updated_at"
AGENT_EXECUTION_SELECT = (
    "id,owner_id,session_id,status,plan,outcomes,pending_approval_ids,reply,created_at"
)

APPROVAL_SELECT = (
    "id,owner_id,action_type,title,summary,payload,status,result,"
    "error_message,decided_at,executed_at"
)


def _missing_table_error(table: str) -> ExternalServiceError:
    return ExternalServiceError(
        "Supabase",
        f"Table '{table}' is missing. Apply migration "
        "20261220140000_agent_sessions_and_executions.sql in Supabase.",
    )


def _row_to_session(row: dict[str, Any]) -> AgentSessionRecord:
    return AgentSessionRecord(
        session_id=UUID(str(row["id"])),
        owner_id=UUID(str(row["owner_id"])),
        title=str(row.get("title") or "New conversation"),
        timezone=str(row.get("timezone") or "Asia/Kolkata"),
        messages=[AgentSessionMessage.model_validate(m) for m in (row.get("messages") or [])],
        last_execution_id=(
            UUID(str(row["last_execution_id"])) if row.get("last_execution_id") else None
        ),
        created_at=str(row.get("created_at")),
        updated_at=str(row.get("updated_at")),
    )


def _row_to_execution(row: dict[str, Any]) -> AgentExecutionRecord:
    return AgentExecutionRecord(
        execution_id=UUID(str(row["id"])),
        session_id=UUID(str(row["session_id"])),
        owner_id=UUID(str(row["owner_id"])),
        status=row["status"],
        plan=row.get("plan") or {},
        outcomes=row.get("outcomes") or [],
        pending_approval_ids=[UUID(str(a)) for a in (row.get("pending_approval_ids") or [])],
        reply=str(row.get("reply") or ""),
        created_at=str(row.get("created_at")),
    )


class AgentRepository(Protocol):
    async def get_or_create_session(
        self,
        session_id: UUID | None,
        user: AuthenticatedUser,
        *,
        timezone: str,
        user_jwt: str | None = None,
    ) -> AgentSessionRecord: ...

    async def list_sessions_for_user(
        self, user: AuthenticatedUser, user_jwt: str | None = None
    ) -> list[AgentSessionRecord]: ...

    async def get_session_for_user(
        self, session_id: UUID, user: AuthenticatedUser, user_jwt: str | None = None
    ) -> AgentSessionRecord: ...

    async def rename_session_for_user(
        self,
        session_id: UUID,
        title: str,
        user: AuthenticatedUser,
        user_jwt: str | None = None,
    ) -> AgentSessionRecord: ...

    async def delete_session_for_user(
        self, session_id: UUID, user: AuthenticatedUser, user_jwt: str | None = None
    ) -> None: ...

    async def append_session_turn(
        self,
        session_id: UUID,
        user: AuthenticatedUser,
        *,
        user_message: str,
        assistant_reply: str,
        execution_id: UUID,
        outcomes: list[Any] | None = None,
        user_jwt: str | None = None,
    ) -> AgentSessionRecord: ...

    async def save_execution(
        self, record: AgentExecutionRecord, user_jwt: str | None = None
    ) -> None: ...

    async def get_execution_for_user(
        self, execution_id: UUID, user: AuthenticatedUser, user_jwt: str | None = None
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
    """Persists conversations, executions and approvals in Supabase (RLS-scoped).

    Session and execution rows live in Postgres so a dashboard refresh or a
    backend restart keeps the conversation. When no user JWT is supplied the
    service role is used and ownership is enforced on every read and write.
    """

    def __init__(self, client: SupabaseClient) -> None:
        self._client = client

    async def _find_session(
        self,
        session_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str | None,
    ) -> AgentSessionRecord | None:
        resp = await self._client.request(
            "GET",
            "/rest/v1/agent_sessions",
            user_jwt=user_jwt,
            use_service_role=user_jwt is None,
            params={
                "select": AGENT_SESSION_SELECT,
                "id": f"eq.{session_id}",
                "owner_id": f"eq.{user.user_id}",
                "limit": "1",
            },
        )
        if resp.status_code == 404:
            raise _missing_table_error("agent_sessions")
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to load agent session ({resp.status_code})"
            )
        rows = resp.json()
        if not rows:
            return None
        record = _row_to_session(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="agent_session")
        return record

    async def get_or_create_session(
        self,
        session_id: UUID | None,
        user: AuthenticatedUser,
        *,
        timezone: str,
        user_jwt: str | None = None,
    ) -> AgentSessionRecord:
        if session_id is not None:
            existing = await self._find_session(session_id, user, user_jwt)
            if existing is not None:
                return existing

        body: dict[str, Any] = {
            "owner_id": str(user.user_id),
            "timezone": timezone,
            "messages": [],
        }
        if session_id is not None:
            body["id"] = str(session_id)

        resp = await self._client.request(
            "POST",
            "/rest/v1/agent_sessions",
            user_jwt=user_jwt,
            use_service_role=user_jwt is None,
            params={"select": AGENT_SESSION_SELECT},
            json_body=body,
            extra_headers={"Prefer": "return=representation"},
        )
        if resp.status_code == 404:
            raise _missing_table_error("agent_sessions")
        if resp.status_code == 409 and session_id is not None:
            existing = await self._find_session(session_id, user, user_jwt)
            if existing is not None:
                return existing
        if resp.status_code not in (200, 201):
            raise ExternalServiceError(
                "Supabase", f"Failed to create agent session ({resp.status_code})"
            )
        rows = resp.json()
        if not rows:
            raise ExternalServiceError("Supabase", "Created agent session not returned")
        record = _row_to_session(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="agent_session")
        return record

    async def list_sessions_for_user(
        self, user: AuthenticatedUser, user_jwt: str | None = None
    ) -> list[AgentSessionRecord]:
        resp = await self._client.request(
            "GET",
            "/rest/v1/agent_sessions",
            user_jwt=user_jwt,
            use_service_role=user_jwt is None,
            params={
                "select": AGENT_SESSION_SELECT,
                "owner_id": f"eq.{user.user_id}",
                "order": "updated_at.desc",
                "limit": "20",
            },
        )
        if resp.status_code == 404:
            raise _missing_table_error("agent_sessions")
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to list agent sessions ({resp.status_code})"
            )
        records = [_row_to_session(row) for row in resp.json()]
        for rec in records:
            enforce_resource_ownership(rec.owner_id, user, resource_name="agent_session")
        return records

    async def get_session_for_user(
        self,
        session_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str | None = None,
    ) -> AgentSessionRecord:
        record = await self._find_session(session_id, user, user_jwt)
        if record is None:
            raise NotFoundError("Agent session not found")
        return record

    async def rename_session_for_user(
        self, session_id: UUID, title: str, user: AuthenticatedUser, user_jwt: str | None = None
    ) -> AgentSessionRecord:
        await self.get_session_for_user(session_id, user, user_jwt)
        resp = await self._client.request(
            "PATCH", "/rest/v1/agent_sessions", user_jwt=user_jwt,
            use_service_role=user_jwt is None,
            params={
                "id": f"eq.{session_id}",
                "owner_id": f"eq.{user.user_id}",
                "select": AGENT_SESSION_SELECT,
            },
            json_body={"title": title, "updated_at": datetime.now(UTC).isoformat()},
            extra_headers={"Prefer": "return=representation"},
        )
        if resp.status_code == 404:
            raise _missing_table_error("agent_sessions")
        if resp.status_code != 200 or not resp.json():
            raise ExternalServiceError(
                "Supabase", f"Failed to rename agent session ({resp.status_code})"
            )
        record = _row_to_session(resp.json()[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="agent_session")
        return record

    async def delete_session_for_user(
        self, session_id: UUID, user: AuthenticatedUser, user_jwt: str | None = None
    ) -> None:
        await self.get_session_for_user(session_id, user, user_jwt)
        resp = await self._client.request(
            "DELETE", "/rest/v1/agent_sessions", user_jwt=user_jwt,
            use_service_role=user_jwt is None,
            params={"id": f"eq.{session_id}", "owner_id": f"eq.{user.user_id}"},
        )
        if resp.status_code == 404:
            raise _missing_table_error("agent_sessions")
        if resp.status_code not in (200, 204):
            raise ExternalServiceError(
                "Supabase", f"Failed to delete agent session ({resp.status_code})"
            )

    async def append_session_turn(
        self,
        session_id: UUID,
        user: AuthenticatedUser,
        *,
        user_message: str,
        assistant_reply: str,
        execution_id: UUID,
        outcomes: list[Any] | None = None,
        user_jwt: str | None = None,
    ) -> AgentSessionRecord:
        rec = await self.get_session_for_user(session_id, user, user_jwt)
        now = datetime.now(UTC).isoformat()
        messages = [
            *(m.model_dump(mode="json") for m in rec.messages),
            {"role": "user", "content": user_message, "timestamp": now},
            {
                "role": "assistant",
                "content": assistant_reply,
                "timestamp": now,
                "outcomes": [
                    outcome.model_dump(mode="json")
                    if hasattr(outcome, "model_dump")
                    else outcome
                    for outcome in (outcomes or [])
                ],
            },
        ][-20:]

        resp = await self._client.request(
            "PATCH",
            "/rest/v1/agent_sessions",
            user_jwt=user_jwt,
            use_service_role=user_jwt is None,
            params={
                "id": f"eq.{session_id}",
                "owner_id": f"eq.{user.user_id}",
                "select": AGENT_SESSION_SELECT,
            },
            json_body={
                "title": (
                    " ".join(user_message.split())[:80]
                    if not rec.messages and rec.title == "New conversation"
                    else rec.title
                ),
                "messages": messages,
                "last_execution_id": str(execution_id),
                "updated_at": now,
            },
            extra_headers={"Prefer": "return=representation"},
        )
        if resp.status_code == 404:
            raise _missing_table_error("agent_sessions")
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to append session turn ({resp.status_code})"
            )
        rows = resp.json()
        if not rows:
            raise NotFoundError("Agent session not found")
        updated = _row_to_session(rows[0])
        enforce_resource_ownership(updated.owner_id, user, resource_name="agent_session")
        return updated

    async def save_execution(
        self, record: AgentExecutionRecord, user_jwt: str | None = None
    ) -> None:
        resp = await self._client.request(
            "POST",
            "/rest/v1/agent_executions",
            user_jwt=user_jwt,
            use_service_role=user_jwt is None,
            params={"select": "id"},
            json_body={
                "id": str(record.execution_id),
                "owner_id": str(record.owner_id),
                "session_id": str(record.session_id),
                "status": record.status,
                "plan": record.plan.model_dump(mode="json"),
                "outcomes": [o.model_dump(mode="json") for o in record.outcomes],
                "pending_approval_ids": [str(a) for a in record.pending_approval_ids],
                "reply": record.reply,
            },
            extra_headers={"Prefer": "return=representation"},
        )
        if resp.status_code == 404:
            raise _missing_table_error("agent_executions")
        if resp.status_code not in (200, 201):
            raise ExternalServiceError(
                "Supabase", f"Failed to save agent execution ({resp.status_code})"
            )

    async def get_execution_for_user(
        self,
        execution_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str | None = None,
    ) -> AgentExecutionRecord:
        resp = await self._client.request(
            "GET",
            "/rest/v1/agent_executions",
            user_jwt=user_jwt,
            use_service_role=user_jwt is None,
            params={
                "select": AGENT_EXECUTION_SELECT,
                "id": f"eq.{execution_id}",
                "owner_id": f"eq.{user.user_id}",
                "limit": "1",
            },
        )
        if resp.status_code == 404:
            raise _missing_table_error("agent_executions")
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Supabase", f"Failed to load agent execution ({resp.status_code})"
            )
        rows = resp.json()
        if not rows:
            raise NotFoundError("Agent execution not found")
        record = _row_to_execution(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="agent_execution")
        return record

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
