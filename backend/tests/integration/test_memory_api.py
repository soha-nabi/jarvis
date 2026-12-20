from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.dependencies import get_gemini_client, get_memory_repository
from app.core.exceptions import ExternalServiceError
from app.core.security import AuthenticatedUser, get_current_user, get_raw_bearer_token
from app.main import create_app
from app.schemas.memory import MemoryRecord
from app.services.memory_service import MemoryService


class InMemoryMemoryRepository:
    def __init__(self) -> None:
        self.items: dict[UUID, MemoryRecord] = {}

    async def list_for_user(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        include_superseded: bool = False,
    ) -> list[MemoryRecord]:
        return [
            m.model_copy(deep=True)
            for m in self.items.values()
            if m.owner_id == user.user_id
            and m.status != "deleted"
            and (include_superseded or m.status != "superseded")
        ]

    async def get_by_id_for_user(
        self,
        memory_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> MemoryRecord:
        from app.core.authorization import enforce_resource_ownership
        from app.core.exceptions import NotFoundError

        item = self.items.get(memory_id)
        if item is None or item.status == "deleted":
            raise NotFoundError("Memory not found")
        enforce_resource_ownership(item.owner_id, user, resource_name="memory")
        return item.model_copy(deep=True)

    async def create_for_user(
        self,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> MemoryRecord:
        now = datetime.now(UTC).isoformat()
        rec = MemoryRecord(
            id=uuid4(),
            owner_id=user.user_id,
            title=payload["title"],
            content=payload["content"],
            note_type=payload.get("note_type", "context"),
            memory_category=payload.get("memory_category", "fact"),
            importance=float(payload.get("importance", 0.6)),
            sensitivity=payload.get("sensitivity", "standard"),
            status=payload.get("status", "active"),
            embedding=payload.get("embedding"),
            created_at=now,
            updated_at=now,
        )
        self.items[rec.id] = rec
        return rec.model_copy(deep=True)

    async def update_for_user(
        self,
        memory_id: UUID,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> MemoryRecord:
        existing = await self.get_by_id_for_user(memory_id, user, user_jwt)
        updated = existing.model_copy(
            update={**payload, "updated_at": datetime.now(UTC).isoformat()}
        )
        self.items[memory_id] = updated
        return updated.model_copy(deep=True)

    async def delete_for_user(
        self,
        memory_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> None:
        await self.get_by_id_for_user(memory_id, user, user_jwt)
        self.items.pop(memory_id, None)


class MockMemoryGeminiClient:
    def __init__(self) -> None:
        self.is_configured = True
        self.fail_extract = False
        self.embeddings_enabled = True

    async def extract_memories(self, conversation_text: str) -> dict[str, Any]:
        if self.fail_extract:
            raise ExternalServiceError("Gemini", "Simulated AI outage")
        return {
            "memories": [
                {
                    "title": "Preferred Meeting Time",
                    "content": "User prefers morning meetings before 11 AM IST.",
                    "memory_category": "preference",
                    "importance": 0.9,
                    "sensitivity": "standard",
                    "replaces_topic": "Preferred Meeting Time",
                },
                {
                    "title": "Medical Note",
                    "content": "Sensitive health appointment detail.",
                    "memory_category": "episodic",
                    "importance": 0.7,
                    "sensitivity": "sensitive",
                },
            ]
        }

    async def embed_text(self, text: str) -> list[float] | None:
        if not self.embeddings_enabled:
            return None
        lower = text.lower()
        if "meeting" in lower or "morning" in lower or "schedule" in lower:
            return [1.0, 0.1, 0.0]
        if "hackathon" in lower or "ai" in lower:
            return [0.1, 1.0, 0.0]
        return [0.0, 0.0, 1.0]


def _setup_memory_test_app() -> tuple[
    TestClient,
    list[AuthenticatedUser],
    InMemoryMemoryRepository,
    MockMemoryGeminiClient,
]:
    app = create_app(Settings(environment="test", gemini_api_key="test-key"))  # noqa: S106
    repo = InMemoryMemoryRepository()
    gemini = MockMemoryGeminiClient()
    user_a = AuthenticatedUser(user_id=uuid4(), email="a@example.com", role="authenticated")
    active_user = [user_a]

    app.dependency_overrides[get_current_user] = lambda: active_user[0]
    app.dependency_overrides[get_raw_bearer_token] = lambda: "test-jwt"
    app.dependency_overrides[get_memory_repository] = lambda: repo
    app.dependency_overrides[get_gemini_client] = lambda: gemini
    return TestClient(app), active_user, repo, gemini


def test_memory_requires_authentication() -> None:
    client = TestClient(create_app())
    assert client.get("/api/v1/memory").status_code == 401
    assert client.post("/api/v1/memory", json={"title": "A", "content": "B"}).status_code == 401
    assert client.post("/api/v1/memory/context", json={"query": "A"}).status_code == 401
    assert (
        client.post("/api/v1/memory/extract", json={"conversation_text": "Hi"}).status_code
        == 401
    )


def test_memory_crud_secret_rejection_consent_dedup_and_contradiction() -> None:
    client, _, _, _ = _setup_memory_test_app()

    # Rejects secrets & unconsented sensitive memory
    assert (
        client.post(
            "/api/v1/memory",
            json={"title": "Key", "content": "api_key=sk_live_1234567890abcdef"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/memory",
            json={
                "title": "Private",
                "content": "Health info",
                "sensitivity": "sensitive",
                "consent_granted": False,
            },
        ).status_code
        == 422
    )

    # Create memory
    r1 = client.post(
        "/api/v1/memory",
        json={
            "title": "Preferred Meeting Time",
            "content": "User prefers evening meetings at 6 PM.",
            "memory_category": "preference",
            "importance": 0.8,
        },
    )
    assert r1.status_code == 201
    id1 = r1.json()["id"]

    # Deduplication returns existing record instead of duplicating
    r_dup = client.post(
        "/api/v1/memory",
        json={
            "title": "Preferred Meeting Time",
            "content": "User prefers evening meetings at 6 PM.",
            "memory_category": "preference",
        },
    )
    assert r_dup.status_code == 201
    assert r_dup.json()["id"] == id1

    # Contradictory update on same topic marks old memory superseded instead of overwriting
    r2 = client.post(
        "/api/v1/memory",
        json={
            "title": "Preferred Meeting Time",
            "content": "User now prefers morning meetings at 9 AM.",
            "memory_category": "preference",
            "importance": 0.9,
        },
    )
    assert r2.status_code == 201
    id2 = r2.json()["id"]
    assert id2 != id1

    active = client.get("/api/v1/memory").json()
    assert [m["id"] for m in active] == [id2]
    all_items = client.get("/api/v1/memory", params={"include_superseded": True}).json()
    superseded = [m for m in all_items if m["id"] == id1][0]
    assert superseded["status"] == "superseded"
    assert superseded["superseded_by"] == id2

    # Review/correct and delete -> excluded from future retrieval
    upd = client.patch(f"/api/v1/memory/{id2}", json={"importance": 0.95})
    assert upd.status_code == 200
    assert upd.json()["importance"] == 0.95

    assert client.delete(f"/api/v1/memory/{id2}").status_code == 204
    assert client.get(f"/api/v1/memory/{id2}").status_code == 404
    ctx = client.post("/api/v1/memory/context", json={"query": "morning meetings"}).json()
    assert ctx["memories"] == []


def test_semantic_and_keyword_retrieval_ranking_and_extraction() -> None:
    client, active_user, repo, gemini = _setup_memory_test_app()
    user_a = active_user[0]
    user_b = AuthenticatedUser(user_id=uuid4(), email="b@example.com", role="authenticated")

    # Extract with auto_save=True -> saves standard, skips unconsented sensitive
    ext = client.post(
        "/api/v1/memory/extract",
        json={
            "conversation_text": "Please schedule my meetings in the morning before 11 AM IST.",
            "auto_save": True,
            "consent_for_sensitive": False,
        },
    )
    assert ext.status_code == 200
    ext_data = ext.json()
    assert len(ext_data["saved_memories"]) == 1
    assert ext_data["skipped_sensitive_count"] == 1
    saved_id = ext_data["saved_memories"][0]["id"]

    # Seed an older lower-importance hackathon memory
    old_id = uuid4()
    repo.items[old_id] = MemoryRecord(
        id=old_id,
        owner_id=user_a.user_id,
        title="Hackathon Goal",
        content="Win the AI hackathon.",
        memory_category="goal",
        importance=0.4,
        embedding=[0.1, 1.0, 0.0],
        created_at=(datetime.now(UTC) - timedelta(days=45)).isoformat(),
    )

    # Semantic retrieval ranks morning meeting memory first
    sem = client.post("/api/v1/memory/context", json={"query": "morning schedule"}).json()
    assert sem["retrieval_mode"] == "semantic"
    assert sem["memories"][0]["memory"]["id"] == saved_id

    # Keyword fallback when embeddings unavailable
    gemini.embeddings_enabled = False
    kw = client.post("/api/v1/memory/context", json={"query": "AI hackathon"}).json()
    assert kw["retrieval_mode"] == "keyword"
    assert kw["memories"][0]["memory"]["id"] == str(old_id)

    # Graceful degradation when Gemini extraction fails
    gemini.fail_extract = True
    deg = client.post(
        "/api/v1/memory/extract",
        json={"conversation_text": "Remember I am in Kolkata timezone."},
    )
    assert deg.status_code == 200
    assert deg.json()["candidates"][0]["memory_category"] == "conversation_context"

    # Cross-user denial
    active_user[0] = user_b
    assert client.get("/api/v1/memory").json() == []
    assert client.get(f"/api/v1/memory/{saved_id}").status_code == 403
    assert client.patch(f"/api/v1/memory/{saved_id}", json={"title": "Hijack"}).status_code == 403
    assert client.delete(f"/api/v1/memory/{saved_id}").status_code == 403
    active_user[0] = user_a


async def test_memory_context_provider_interface() -> None:
    repo = InMemoryMemoryRepository()
    gemini = MockMemoryGeminiClient()
    svc = MemoryService(repo, gemini)  # type: ignore[arg-type]
    user = AuthenticatedUser(user_id=uuid4(), email="u@example.com", role="authenticated")
    await repo.create_for_user(
        {
            "title": "Focus",
            "content": "Prefer remote AI hackathons",
            "memory_category": "preference",
        },
        user,
        "jwt",
    )
    ctx = await svc.get_relevant_context(
        user, "jwt", "remote hackathons", categories=["preference"]
    )
    assert len(ctx.memories) == 1
