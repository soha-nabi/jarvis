from app.core.dependencies import get_rate_limiter
from app.core.rate_limit import SlidingWindowRateLimiter
from tests.integration.test_kipps_n8n_api import _setup_kipps_n8n_app


def test_kipps_public_search_returns_provider_results() -> None:
    client, *_ = _setup_kipps_n8n_app()

    response = client.post(
        "/api/v1/kipps/search",
        headers={"x-kipps-secret": "kipps-secret-123"},
        json={"query": "AI hackathons"},
    )

    assert response.status_code == 200
    results = response.json()["results"]
    assert results
    assert results[0] == {
        "title": "AI Hackathon 2026",
        "description": "Build autonomous agents. Deadline: 2026-12-25T23:59:00Z. Online.",
        "source_url": "https://hackathons.example.com/ai-2026/",
    }


def test_kipps_public_search_requires_kipps_secret() -> None:
    client, *_ = _setup_kipps_n8n_app()

    response = client.post("/api/v1/kipps/search", json={"query": "public information"})

    assert response.status_code == 401


def test_kipps_public_search_validates_query_and_rejects_user_context() -> None:
    client, *_ = _setup_kipps_n8n_app()
    headers = {"x-kipps-secret": "kipps-secret-123"}

    blank = client.post("/api/v1/kipps/search", headers=headers, json={"query": "   "})
    oversized = client.post(
        "/api/v1/kipps/search",
        headers=headers,
        json={"query": "x" * 501},
    )
    user_context = client.post(
        "/api/v1/kipps/search",
        headers=headers,
        json={"query": "public information", "user_id": "arbitrary"},
    )

    assert blank.status_code == 422
    assert oversized.status_code == 422
    assert user_context.status_code == 422


def test_kipps_public_search_is_rate_limited() -> None:
    client, *_ = _setup_kipps_n8n_app()
    limiter = SlidingWindowRateLimiter(max_requests=1, window_seconds=60)
    client.app.dependency_overrides[get_rate_limiter] = lambda: limiter
    headers = {"x-kipps-secret": "kipps-secret-123"}
    body = {"query": "public information"}

    first = client.post("/api/v1/kipps/search", headers=headers, json=body)
    second = client.post("/api/v1/kipps/search", headers=headers, json=body)

    assert first.status_code == 200
    assert second.status_code == 429
