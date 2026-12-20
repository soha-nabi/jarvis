from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.dependencies import (
    get_commitment_repository,
    get_gemini_client,
    get_linkup_provider,
    get_opportunity_repository,
    get_tavily_provider,
)
from app.core.security import AuthenticatedUser, get_current_user, get_raw_bearer_token
from app.integrations.web_search import SearchProviderError
from app.main import create_app
from app.schemas.web_intelligence import SavedOpportunityRecord, SearchHit
from tests.integration.test_tasks_api import InMemoryCommitmentRepository


class InMemoryOpportunityRepository:
    def __init__(self) -> None:
        self.items: dict[UUID, SavedOpportunityRecord] = {}

    async def list_for_user(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        category: str | None = None,
        status: str | None = None,
    ) -> list[SavedOpportunityRecord]:
        results = []
        for item in self.items.values():
            if item.owner_id != user.user_id:
                continue
            if category is not None and item.category != category:
                continue
            if status is not None and item.status != status:
                continue
            results.append(item.model_copy(deep=True))
        return results

    async def get_by_id_for_user(
        self,
        opportunity_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> SavedOpportunityRecord:
        from app.core.authorization import enforce_resource_ownership
        from app.core.exceptions import NotFoundError

        item = self.items.get(opportunity_id)
        if item is None:
            raise NotFoundError("Opportunity not found")
        enforce_resource_ownership(item.owner_id, user, resource_name="opportunity")
        return item.model_copy(deep=True)

    async def create_for_user(
        self,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> SavedOpportunityRecord:
        now = datetime.now(UTC).isoformat()
        rec = SavedOpportunityRecord(
            id=uuid4(),
            owner_id=user.user_id,
            title=payload["title"],
            summary=payload.get("summary"),
            url=payload["url"],
            source_provider=payload.get("source_provider", "manual"),
            category=payload.get("category", "general"),
            deadline_at=payload.get("deadline_at"),
            status=payload.get("status", "new"),
            relevance_score=payload.get("relevance_score"),
            created_at=now,
            updated_at=now,
        )
        self.items[rec.id] = rec
        return rec.model_copy(deep=True)

    async def update_for_user(
        self,
        opportunity_id: UUID,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> SavedOpportunityRecord:
        existing = await self.get_by_id_for_user(opportunity_id, user, user_jwt)
        updated = existing.model_copy(
            update={**payload, "updated_at": datetime.now(UTC).isoformat()}
        )
        self.items[opportunity_id] = updated
        return updated.model_copy(deep=True)


class MockSearchProvider:
    def __init__(
        self,
        provider_name: Literal["tavily", "linkup"],
        *,
        is_configured: bool = True,
    ) -> None:
        self.provider_name = provider_name
        self.is_configured = is_configured
        self.fail_with: SearchProviderError | None = None
        self.hits: list[SearchHit] = [
            SearchHit(
                title="AI Hackathon 2026",
                url="https://hackathons.example.com/ai-2026/",
                snippet="Build autonomous agents. Deadline: 2026-12-25T23:59:00Z. Online.",
                score=0.95,
                provider=provider_name,
            ),
            SearchHit(
                title="AI Hackathon 2026 Duplicate",
                url="https://hackathons.example.com/ai-2026",
                snippet="Duplicate URL with no trailing slash.",
                score=0.80,
                provider=provider_name,
            ),
        ]

    async def search(
        self,
        query: str,
        *,
        max_results: int = 6,
        search_depth: str = "basic",
    ) -> list[SearchHit]:
        if self.fail_with is not None:
            raise self.fail_with
        return list(self.hits)[:max_results]


class MockWebGeminiClient:
    def __init__(self, *, is_configured: bool = True) -> None:
        self.is_configured = is_configured
        self.fail = False

    async def summarize_web_results(
        self, *, query: str, hits: list[dict[str, Any]]
    ) -> dict[str, Any]:
        if self.fail:
            from app.core.exceptions import ExternalServiceError

            raise ExternalServiceError("Gemini", "Simulated failure")
        return {"summary": f"Found {len(hits)} verified results for {query}."}

    async def extract_and_rank_opportunities(
        self,
        *,
        query: str,
        opportunity_type: str,
        preferences: str | None,
        hits: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if self.fail:
            from app.core.exceptions import ExternalServiceError

            raise ExternalServiceError("Gemini", "Simulated failure")
        return {
            "summary": "Ranked top opportunities.",
            "opportunities": [
                {
                    "title": "AI Hackathon 2026",
                    "description": "Build autonomous agents.",
                    "organizer": "unknown",
                    "location": "Online",
                    "event_date": "unknown",
                    "registration_deadline": "2026-12-25T23:59:00Z",
                    "eligibility": "unknown",
                    # Fabricated link not in retrieved hits -> must be stripped to 'unknown'
                    "registration_link": "https://evil-phishing.example.com/register",
                    "source_url": "https://hackathons.example.com/ai-2026/",
                    "relevance_score": 0.96,
                }
            ],
        }


def _setup_web_test_app() -> tuple[
    TestClient,
    list[AuthenticatedUser],
    MockSearchProvider,
    MockSearchProvider,
    MockWebGeminiClient,
    InMemoryOpportunityRepository,
    InMemoryCommitmentRepository,
]:
    settings = Settings(
        environment="test",
        tavily_api_key="tavily-test-key",  # noqa: S106
        linkup_api_key="linkup-test-key",  # noqa: S106
        gemini_api_key="gemini-test-key",  # noqa: S106
    )
    app = create_app(settings)
    tavily = MockSearchProvider("tavily")
    linkup = MockSearchProvider("linkup")
    gemini = MockWebGeminiClient()
    opp_repo = InMemoryOpportunityRepository()
    commit_repo = InMemoryCommitmentRepository()

    user_a = AuthenticatedUser(user_id=uuid4(), email="a@example.com", role="authenticated")
    active_user = [user_a]

    app.dependency_overrides[get_current_user] = lambda: active_user[0]
    app.dependency_overrides[get_raw_bearer_token] = lambda: "test-jwt"
    app.dependency_overrides[get_tavily_provider] = lambda: tavily
    app.dependency_overrides[get_linkup_provider] = lambda: linkup
    app.dependency_overrides[get_gemini_client] = lambda: gemini
    app.dependency_overrides[get_opportunity_repository] = lambda: opp_repo
    app.dependency_overrides[get_commitment_repository] = lambda: commit_repo

    return TestClient(app), active_user, tavily, linkup, gemini, opp_repo, commit_repo


def test_web_endpoints_require_authentication() -> None:
    app = create_app()
    client = TestClient(app)

    assert client.post("/api/v1/web/search", json={"query": "ai"}).status_code == 401
    assert (
        client.post("/api/v1/web/opportunities/discover", json={"query": "ai"}).status_code == 401
    )
    assert client.get("/api/v1/web/opportunities").status_code == 401
    assert (
        client.post(
            f"/api/v1/web/opportunities/{uuid4()}/convert-to-commitment",
            json={"confirmed": True},
        ).status_code
        == 401
    )


def test_search_primary_dedup_and_fallback_to_linkup() -> None:
    client, _, tavily, linkup, _, _, _ = _setup_web_test_app()

    # Primary Tavily succeeds and deduplicates trailing-slash duplicate URL
    res = client.post("/api/v1/web/search", json={"query": "AI hackathons"})
    assert res.status_code == 200
    body = res.json()
    assert body["provider_used"] == "tavily"
    assert body["fallback_used"] is False
    assert len(body["results"]) == 1
    assert "Found 1 verified results" in body["summary"]

    # Tavily times out -> gracefully falls back to Linkup
    tavily.fail_with = SearchProviderError("tavily", "Tavily request failed: ReadTimeout")
    fb = client.post("/api/v1/web/search", json={"query": "AI hackathons"})
    assert fb.status_code == 200
    assert fb.json()["provider_used"] == "linkup"
    assert fb.json()["fallback_used"] is True

    # Both rate-limited -> 429
    tavily.fail_with = SearchProviderError("tavily", "Rate limited", rate_limited=True)
    linkup.fail_with = SearchProviderError("linkup", "Rate limited", rate_limited=True)
    rl = client.post("/api/v1/web/search", json={"query": "AI hackathons"})
    assert rl.status_code == 429


def test_discover_opportunities_prevents_fabrication_and_converts_with_confirmation() -> None:
    client, active_user, _, _, gemini, _, _ = _setup_web_test_app()
    user_a = active_user[0]
    user_b = AuthenticatedUser(user_id=uuid4(), email="b@example.com", role="authenticated")

    disc = client.post(
        "/api/v1/web/opportunities/discover",
        json={
            "query": "AI agent hackathons",
            "opportunity_type": "hackathon",
            "preferences": "remote",
            "save": True,
        },
    )
    assert disc.status_code == 200
    data = disc.json()
    assert len(data["opportunities"]) == 1
    opp = data["opportunities"][0]
    assert opp["organizer"] == "unknown"
    assert opp["eligibility"] == "unknown"
    # Fabricated registration link was stripped to 'unknown'
    assert opp["registration_link"] == "unknown"
    assert opp["source_url"] == "https://hackathons.example.com/ai-2026/"
    assert len(data["saved_records"]) == 1
    saved_id = data["saved_records"][0]["id"]

    # Graceful degradation when Gemini fails
    gemini.fail = True
    degraded = client.post(
        "/api/v1/web/opportunities/discover",
        json={"query": "AI internships", "opportunity_type": "internship", "save": False},
    )
    assert degraded.status_code == 200
    assert len(degraded.json()["opportunities"]) == 1
    assert degraded.json()["opportunities"][0]["registration_deadline"] == "unknown"

    # SSRF protection on manual save
    ssrf_resp = client.post(
        "/api/v1/web/opportunities",
        json={"title": "Metadata", "url": "http://169.254.169.254/latest/meta-data"},
    )
    assert ssrf_resp.status_code == 400

    # Converting to commitment requires confirmed=True
    unconfirmed = client.post(
        f"/api/v1/web/opportunities/{saved_id}/convert-to-commitment",
        json={"confirmed": False},
    )
    assert unconfirmed.status_code == 400

    confirmed = client.post(
        f"/api/v1/web/opportunities/{saved_id}/convert-to-commitment",
        json={"confirmed": True, "priority": "high"},
    )
    assert confirmed.status_code == 201
    assert confirmed.json()["title"] == "AI Hackathon 2026"
    assert confirmed.json()["priority"] == "high"

    # Cross-user denial
    active_user[0] = user_b
    assert client.get("/api/v1/web/opportunities").json() == []
    assert (
        client.post(
            f"/api/v1/web/opportunities/{saved_id}/convert-to-commitment",
            json={"confirmed": True},
        ).status_code
        == 403
    )
    active_user[0] = user_a


def test_health_reports_tavily_and_linkup_separately() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment="test",
        tavily_api_key="tavily-only",  # noqa: S106
        linkup_api_key="",  # noqa: S106
    )
    app = create_app(settings)
    with TestClient(app) as client:
        ready = client.get("/health/ready")
        assert ready.status_code == 200
        deps = {d["name"]: d for d in ready.json()["dependencies"]}
        assert deps["tavily"]["state"] == "configured"
        assert deps["linkup"]["state"] == "unconfigured"
