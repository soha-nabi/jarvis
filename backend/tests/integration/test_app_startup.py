from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.health.checks import DependencyCheckResult, HealthRegistry
from app.main import create_app


async def test_app_lifespan_health_and_openapi() -> None:
    app = create_app(Settings(_env_file=None, environment="test"))
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            live = await client.get("/health/live")
            assert live.status_code == 200
            assert live.json()["status"] == "alive"

            startup = await client.get("/health/startup")
            assert startup.status_code == 200
            assert startup.json()["status"] == "started"

            ready = await client.get("/health/ready")
            assert ready.status_code == 200
            assert ready.json()["status"] == "ready"

            meta = await client.get("/api/v1/meta")
            assert meta.status_code == 200
            assert meta.json()["api_version"] == "v1"

            docs = await client.get("/docs")
            assert docs.status_code == 200

            openapi = await client.get("/openapi.json")
            assert openapi.status_code == 200
            assert "/health/ready" in openapi.json()["paths"]


async def test_readiness_returns_503_when_required_dependency_unavailable() -> None:
    app = create_app(Settings(_env_file=None, environment="test"))

    class DownRequired:
        name = "supabase"
        required = True

        async def check(self, _settings: Settings) -> DependencyCheckResult:
            return DependencyCheckResult(
                name="supabase",
                state="unavailable",
                required=True,
                message="down",
            )

    async with app.router.lifespan_context(app):
        registry = HealthRegistry([DownRequired()])
        app.state.health_registry = registry
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            ready = await client.get("/health/ready")
            assert ready.status_code == 503
            assert ready.json()["status"] == "not_ready"
