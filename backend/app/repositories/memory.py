from typing import Any, Protocol
from uuid import UUID

from app.core.authorization import enforce_resource_ownership
from app.core.exceptions import ExternalServiceError, NotFoundError
from app.core.security import AuthenticatedUser
from app.integrations.supabase_client import SupabaseClient
from app.schemas.memory import MemoryCategory, MemoryRecord, NoteType

PERSONAL_NOTES_SELECT = (
    "id,owner_id,title,content,note_type,converted_commitment_id,created_at,updated_at"
)

_NOTE_TYPE_TO_MEMORY_CATEGORY: dict[str, MemoryCategory] = {
    "context": "conversation_context",
    "promise": "long_term",
    "idea": "fact",
    "voice": "episodic",
    "screenshot": "episodic",
}

_MEMORY_CATEGORY_TO_NOTE_TYPE: dict[MemoryCategory, NoteType] = {
    "conversation_context": "context",
    "long_term": "promise",
    "preference": "context",
    "goal": "promise",
    "fact": "idea",
    "episodic": "voice",
}


def note_type_for_category(category: MemoryCategory, explicit: NoteType | None = None) -> NoteType:
    if explicit is not None:
        return explicit
    return _MEMORY_CATEGORY_TO_NOTE_TYPE.get(category, "context")


def _row_to_memory(row: dict[str, Any]) -> MemoryRecord:
    note_type = str(row.get("note_type") or "context")
    inferred_category = _NOTE_TYPE_TO_MEMORY_CATEGORY.get(note_type, "fact")
    return MemoryRecord(
        id=UUID(str(row["id"])),
        owner_id=UUID(str(row["owner_id"])),
        title=str(row["title"]),
        content=str(row["content"]),
        note_type=note_type,  # type: ignore[arg-type]
        memory_category=row.get("memory_category") or inferred_category,
        importance=float(row.get("importance", 0.6)),
        sensitivity=row.get("sensitivity") or "standard",
        status=row.get("status") or "active",
        superseded_by=(
            UUID(str(row["superseded_by"])) if row.get("superseded_by") else None
        ),
        converted_commitment_id=(
            UUID(str(row["converted_commitment_id"]))
            if row.get("converted_commitment_id")
            else None
        ),
        created_at=row.get("created_at"),
        updated_at=row.get("updated_at"),
    )


class MemoryRepository(Protocol):
    async def list_for_user(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        include_superseded: bool = False,
    ) -> list[MemoryRecord]: ...

    async def get_by_id_for_user(
        self,
        memory_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> MemoryRecord: ...

    async def create_for_user(
        self,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> MemoryRecord: ...

    async def update_for_user(
        self,
        memory_id: UUID,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> MemoryRecord: ...

    async def delete_for_user(
        self,
        memory_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> None: ...


class SupabaseMemoryRepository:
    """RLS-scoped repository reusing public.personal_notes for Personal Memory."""

    def __init__(self, client: SupabaseClient) -> None:
        self._client = client

    async def list_for_user(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        include_superseded: bool = False,
    ) -> list[MemoryRecord]:
        resp = await self._client.request(
            "GET",
            "/rest/v1/personal_notes",
            user_jwt=user_jwt,
            params={
                "select": PERSONAL_NOTES_SELECT,
                "owner_id": f"eq.{user.user_id}",
                "order": "created_at.desc",
            },
        )
        if resp.status_code != 200:
            raise ExternalServiceError("Supabase", f"Failed to list memories ({resp.status_code})")
        rows: list[dict[str, Any]] = resp.json()
        records = [_row_to_memory(row) for row in rows]
        for rec in records:
            enforce_resource_ownership(rec.owner_id, user, resource_name="memory")
        return [
            rec
            for rec in records
            if rec.status != "deleted" and (include_superseded or rec.status != "superseded")
        ]

    async def get_by_id_for_user(
        self,
        memory_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> MemoryRecord:
        resp = await self._client.request(
            "GET",
            "/rest/v1/personal_notes",
            user_jwt=user_jwt,
            params={"select": PERSONAL_NOTES_SELECT, "id": f"eq.{memory_id}", "limit": "1"},
        )
        if resp.status_code != 200:
            raise ExternalServiceError("Supabase", f"Failed to fetch memory ({resp.status_code})")
        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise NotFoundError("Memory not found")
        record = _row_to_memory(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="memory")
        if record.status == "deleted":
            raise NotFoundError("Memory not found")
        return record

    async def create_for_user(
        self,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> MemoryRecord:
        db_payload = {
            "title": payload["title"],
            "content": payload["content"],
            "note_type": payload.get("note_type", "context"),
        }
        if not user_jwt:
            # Server-side caller: auth.uid() is empty under the service role.
            db_payload["owner_id"] = str(user.user_id)
        resp = await self._client.request(
            "POST",
            "/rest/v1/personal_notes",
            user_jwt=user_jwt,
            params={"select": PERSONAL_NOTES_SELECT},
            json_body=db_payload,
            extra_headers={"Prefer": "return=representation"},
        )
        if resp.status_code not in (200, 201):
            raise ExternalServiceError("Supabase", f"Failed to save memory ({resp.status_code})")
        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise ExternalServiceError("Supabase", "Saved memory not returned")
        record = _row_to_memory(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="memory")
        return record.model_copy(
            update={
                "memory_category": payload.get("memory_category", record.memory_category),
                "importance": payload.get("importance", record.importance),
                "sensitivity": payload.get("sensitivity", record.sensitivity),
            }
        )

    async def update_for_user(
        self,
        memory_id: UUID,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> MemoryRecord:
        await self.get_by_id_for_user(memory_id, user, user_jwt)
        db_payload = {
            k: v for k, v in payload.items() if k in ("title", "content", "note_type")
        }
        if not db_payload:
            return await self.get_by_id_for_user(memory_id, user, user_jwt)

        resp = await self._client.request(
            "PATCH",
            "/rest/v1/personal_notes",
            user_jwt=user_jwt,
            params={
                "id": f"eq.{memory_id}",
                "owner_id": f"eq.{user.user_id}",
                "select": PERSONAL_NOTES_SELECT,
            },
            json_body=db_payload,
            extra_headers={"Prefer": "return=representation"},
        )
        if resp.status_code != 200:
            raise ExternalServiceError("Supabase", f"Failed to update memory ({resp.status_code})")
        rows: list[dict[str, Any]] = resp.json()
        if not rows:
            raise NotFoundError("Memory not found")
        record = _row_to_memory(rows[0])
        enforce_resource_ownership(record.owner_id, user, resource_name="memory")
        return record

    async def delete_for_user(
        self,
        memory_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> None:
        await self.get_by_id_for_user(memory_id, user, user_jwt)
        resp = await self._client.request(
            "DELETE",
            "/rest/v1/personal_notes",
            user_jwt=user_jwt,
            params={"id": f"eq.{memory_id}", "owner_id": f"eq.{user.user_id}"},
        )
        if resp.status_code not in (200, 204):
            raise ExternalServiceError("Supabase", f"Failed to delete memory ({resp.status_code})")
