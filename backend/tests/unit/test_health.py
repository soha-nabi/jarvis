import pytest

from app.core.config import Settings
from app.health.checks import (
    CredentialConfigChecker,
    DependencyCheckResult,
    HealthRegistry,
    build_default_health_registry,
)


class FailingRequiredChecker:
    name = "required_db"
    required = True

    async def check(self, _settings: Settings) -> DependencyCheckResult:
        return DependencyCheckResult(
            name=self.name,
            state="unavailable",
            required=True,
            message="Database unreachable",
        )


async def test_default_health_registry_reports_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for env_key in (
        "SUPABASE_URL",
        "SUPABASE_ANON_KEY",
        "N8N_WEBHOOK_URL",
        "KIPPS_API_KEY",
        "KIPPS_WORKFLOW_WEBHOOK_URL",
        "GEMINI_API_KEY",
        "GOOGLE_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
        "TAVILY_API_KEY",
        "LINKUP_API_KEY",
    ):
        monkeypatch.delenv(env_key, raising=False)
    settings = Settings(_env_file=None)
    registry = build_default_health_registry()
    results = await registry.run_all(settings)
    names = {r.name for r in results}
    assert {
        "supabase",
        "n8n",
        "kipps",
        "gemini",
        "gmail",
        "google_calendar",
        "web_search",
    }.issubset(names)
    assert all(r.state == "unconfigured" for r in results)


async def test_credential_checker_reports_configured_when_present() -> None:
    settings = Settings(
        _env_file=None,
        supabase_url="https://example.supabase.co",
        supabase_anon_key="sb_publishable_test123",
    )
    checker = CredentialConfigChecker(
        "supabase",
        required=True,
        env_check=("supabase_url", "supabase_anon_key"),
    )
    result = await checker.check(settings)
    assert result.state == "configured"


async def test_registry_can_extend_with_custom_checker() -> None:
    settings = Settings(_env_file=None)
    registry = HealthRegistry()
    registry.register(FailingRequiredChecker())
    results = await registry.run_all(settings)
    assert len(results) == 1
    assert results[0].state == "unavailable"
