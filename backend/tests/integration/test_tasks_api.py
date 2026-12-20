from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.core.dependencies import get_commitment_repository
from app.core.security import AuthenticatedUser, get_current_user, get_raw_bearer_token
from app.main import create_app
from app.repositories.commitments import (
    CommitmentRecord,
    SupabaseCommitmentRepository,
)
from app.schemas.tasks import TaskFollowUpMetadata


class InMemoryCommitmentRepository:
    """In-memory repository enforcing the same ownership rules as SupabaseCommitmentRepository."""

    def __init__(self) -> None:
        self.items: dict[UUID, CommitmentRecord] = {}
        self.followups: dict[UUID, list[TaskFollowUpMetadata]] = {}

    async def list_for_user(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        status: str | None = None,
        priority: str | None = None,
        include_followups: bool = False,
    ) -> list[CommitmentRecord]:
        results: list[CommitmentRecord] = []
        for item in self.items.values():
            if item.owner_id != user.user_id:
                continue
            if status is not None and item.status != status:
                continue
            if priority is not None and item.priority != priority:
                continue
            copy = item.model_copy(deep=True)
            if include_followups:
                copy.follow_ups = list(self.followups.get(item.id, []))
            results.append(copy)
        return results

    async def get_by_id_for_user(
        self,
        commitment_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        include_followups: bool = False,
    ) -> CommitmentRecord:
        from app.core.authorization import enforce_resource_ownership
        from app.core.exceptions import NotFoundError

        item = self.items.get(commitment_id)
        if item is None:
            raise NotFoundError("Commitment not found")
        enforce_resource_ownership(item.owner_id, user, resource_name="commitment")
        copy = item.model_copy(deep=True)
        if include_followups:
            copy.follow_ups = list(self.followups.get(item.id, []))
        return copy

    async def create_for_user(
        self,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CommitmentRecord:
        now = datetime.now(UTC).isoformat()
        record = CommitmentRecord(
            id=uuid4(),
            owner_id=user.user_id,
            title=payload["title"],
            details=payload.get("details"),
            status=payload["status"],
            priority=payload["priority"],
            due_at=payload.get("due_at"),
            source=payload["source"],
            completed_at=payload.get("completed_at"),
            created_at=now,
            updated_at=now,
        )
        self.items[record.id] = record
        return record.model_copy(deep=True)

    async def update_for_user(
        self,
        commitment_id: UUID,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CommitmentRecord:
        existing = await self.get_by_id_for_user(commitment_id, user, user_jwt)
        updated = existing.model_copy(
            update={**payload, "updated_at": datetime.now(UTC).isoformat()}
        )
        self.items[commitment_id] = updated
        return updated.model_copy(deep=True)

    async def delete_for_user(
        self,
        commitment_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> None:
        await self.get_by_id_for_user(commitment_id, user, user_jwt)
        self.items.pop(commitment_id, None)
        self.followups.pop(commitment_id, None)

    async def create_followup_for_commitment(
        self,
        commitment_id: UUID,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> TaskFollowUpMetadata:
        await self.get_by_id_for_user(commitment_id, user, user_jwt)
        followup = TaskFollowUpMetadata(
            id=uuid4(),
            commitment_id=commitment_id,
            template_name=payload["template_name"],
            channel=payload["channel"],
            scheduled_for=payload["scheduled_for"],
            status="scheduled",
            payload=payload.get("payload", {}),
        )
        self.followups.setdefault(commitment_id, []).append(followup)
        return followup


def _build_client(
    repo: InMemoryCommitmentRepository,
    active_user: list[AuthenticatedUser],
) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_commitment_repository] = lambda: repo
    app.dependency_overrides[get_current_user] = lambda: active_user[0]
    app.dependency_overrides[get_raw_bearer_token] = lambda: "test-jwt"
    return TestClient(app)


def test_tasks_require_authentication() -> None:
    app = create_app()
    client = TestClient(app)

    assert client.get("/api/v1/tasks").status_code == 401
    assert client.post("/api/v1/tasks", json={"title": "Test"}).status_code == 401
    assert client.get(f"/api/v1/tasks/{uuid4()}").status_code == 401
    assert client.patch(f"/api/v1/tasks/{uuid4()}", json={"title": "X"}).status_code == 401
    assert client.post(f"/api/v1/tasks/{uuid4()}/complete").status_code == 401
    assert client.delete(f"/api/v1/tasks/{uuid4()}").status_code == 401


def test_task_crud_lifecycle_and_followup_metadata() -> None:
    user_a = AuthenticatedUser(user_id=uuid4(), email="a@example.com", role="authenticated")
    repo = InMemoryCommitmentRepository()
    client = _build_client(repo, [user_a])

    # Create with deadline, priority, and follow-up metadata
    create_resp = client.post(
        "/api/v1/tasks",
        json={
            "title": "  Prepare hackathon demo  ",
            "details": "Verify WhatsApp & FastAPI flow",
            "priority": "high",
            "due_at": "2026-12-20T18:00:00Z",
            "source": "whatsapp",
            "follow_up": {
                "template_name": "jarvis_commitment_reminder",
                "channel": "whatsapp",
                "scheduled_for": "2026-12-20T17:00:00Z",
                "payload": {"minutes_before": 60},
            },
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    task_id = created["id"]
    assert created["title"] == "Prepare hackathon demo"
    assert created["priority"] == "high"
    assert created["status"] == "planned"
    assert len(created["follow_ups"]) == 1
    assert created["follow_ups"][0]["template_name"] == "jarvis_commitment_reminder"

    # List with filter
    list_resp = client.get("/api/v1/tasks", params={"priority": "high", "include_followups": True})
    assert list_resp.status_code == 200
    items = list_resp.json()
    assert len(items) == 1
    assert items[0]["id"] == task_id
    assert len(items[0]["follow_ups"]) == 1

    # Get single
    get_resp = client.get(f"/api/v1/tasks/{task_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["title"] == "Prepare hackathon demo"

    # Update
    patch_resp = client.patch(
        f"/api/v1/tasks/{task_id}",
        json={"status": "in_progress", "priority": "normal"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "in_progress"
    assert patch_resp.json()["priority"] == "normal"
    assert patch_resp.json()["completed_at"] is None

    # Complete
    complete_resp = client.post(f"/api/v1/tasks/{task_id}/complete")
    assert complete_resp.status_code == 200
    assert complete_resp.json()["status"] == "completed"
    assert complete_resp.json()["completed_at"] is not None

    # Delete
    delete_resp = client.delete(f"/api/v1/tasks/{task_id}")
    assert delete_resp.status_code == 204
    assert client.get(f"/api/v1/tasks/{task_id}").status_code == 404


def test_task_validation_errors() -> None:
    user_a = AuthenticatedUser(user_id=uuid4(), email="a@example.com", role="authenticated")
    repo = InMemoryCommitmentRepository()
    client = _build_client(repo, [user_a])

    assert client.post("/api/v1/tasks", json={"title": "   "}).status_code == 422
    assert (
        client.post("/api/v1/tasks", json={"title": "Valid", "priority": "urgent"}).status_code
        == 422
    )
    assert client.patch(f"/api/v1/tasks/{uuid4()}", json={}).status_code == 422


def test_cross_user_access_denied() -> None:
    user_a = AuthenticatedUser(user_id=uuid4(), email="a@example.com", role="authenticated")
    user_b = AuthenticatedUser(user_id=uuid4(), email="b@example.com", role="authenticated")
    repo = InMemoryCommitmentRepository()
    active_user = [user_a]
    client = _build_client(repo, active_user)

    create_resp = client.post("/api/v1/tasks", json={"title": "Private task"})
    assert create_resp.status_code == 201
    task_id = create_resp.json()["id"]

    # Switch authenticated user to user_b
    active_user[0] = user_b

    assert client.get("/api/v1/tasks").json() == []
    assert client.get(f"/api/v1/tasks/{task_id}").status_code == 403
    assert client.patch(f"/api/v1/tasks/{task_id}", json={"title": "Hijacked"}).status_code == 403
    assert client.post(f"/api/v1/tasks/{task_id}/complete").status_code == 403
    assert client.delete(f"/api/v1/tasks/{task_id}").status_code == 403


async def test_supabase_commitment_repository_crud_with_mock_client() -> None:
    from unittest.mock import AsyncMock, MagicMock

    user = AuthenticatedUser(user_id=uuid4(), email="u@example.com", role="authenticated")
    task_id = uuid4()
    row = {
        "id": str(task_id),
        "owner_id": str(user.user_id),
        "title": "Submit report",
        "details": None,
        "status": "planned",
        "priority": "normal",
        "due_at": None,
        "source": "manual",
        "completed_at": None,
    }

    mock_client = MagicMock()
    created_resp = MagicMock(status_code=201)
    created_resp.json.return_value = [row]
    get_resp = MagicMock(status_code=200)
    get_resp.json.return_value = [row]
    patch_resp = MagicMock(status_code=200)
    patch_resp.json.return_value = [{**row, "status": "completed"}]
    delete_resp = MagicMock(status_code=204)

    mock_client.request = AsyncMock(
        side_effect=[created_resp, get_resp, patch_resp, get_resp, delete_resp]
    )

    repo = SupabaseCommitmentRepository(mock_client)
    created = await repo.create_for_user({"title": "Submit report"}, user, "jwt")
    assert created.id == task_id

    updated = await repo.update_for_user(task_id, {"status": "completed"}, user, "jwt")
    assert updated.status == "completed"

    await repo.delete_for_user(task_id, user, "jwt")
    assert mock_client.request.await_count == 5
