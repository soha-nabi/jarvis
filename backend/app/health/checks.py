import asyncio
from typing import Literal, Protocol

from pydantic import BaseModel

from app.core.config import Settings
from app.integrations.supabase_client import SupabaseClient

DependencyState = Literal["healthy", "configured", "unconfigured", "degraded", "unavailable"]


class DependencyCheckResult(BaseModel):
    """Standardized health status for a single external or internal dependency."""

    name: str
    state: DependencyState
    required: bool = False
    message: str


class DependencyChecker(Protocol):
    """Extensible interface for dependency health checks."""

    name: str
    required: bool

    async def check(self, settings: Settings) -> DependencyCheckResult: ...


class SupabaseHealthChecker:
    """Checks Supabase configuration and performs a non-destructive connectivity check."""

    name = "supabase"
    required = False

    def __init__(self, client: SupabaseClient | None = None) -> None:
        self._client = client

    async def check(self, settings: Settings) -> DependencyCheckResult:
        if not settings.supabase_url or not settings.has_secret(settings.supabase_anon_key):
            return DependencyCheckResult(
                name=self.name,
                state="unconfigured",
                required=self.required,
                message="Missing credentials: SUPABASE_URL, SUPABASE_ANON_KEY",
            )

        client = self._client or SupabaseClient(settings)
        try:
            ok, msg = await client.check_connection()
            return DependencyCheckResult(
                name=self.name,
                state="healthy" if ok else "unavailable",
                required=self.required,
                message=msg,
            )
        finally:
            if self._client is None:
                await client.close()


class CredentialConfigChecker:
    """Checks whether required credentials for an integration are configured."""

    def __init__(
        self,
        name: str,
        *,
        required: bool = False,
        env_check: tuple[str, ...],
    ) -> None:
        self.name = name
        self.required = required
        self._env_check = env_check

    async def check(self, settings: Settings) -> DependencyCheckResult:
        missing: list[str] = []
        for field_name in self._env_check:
            val = getattr(settings, field_name, "")
            if hasattr(val, "get_secret_value"):
                is_present = bool(val.get_secret_value().strip())
            else:
                is_present = bool(str(val).strip())
            if not is_present:
                missing.append(field_name.upper())

        if missing:
            return DependencyCheckResult(
                name=self.name,
                state="unconfigured",
                required=self.required,
                message=f"Missing credentials: {', '.join(missing)}",
            )

        return DependencyCheckResult(
            name=self.name,
            state="configured",
            required=self.required,
            message="Credentials configured (live probe not executed)",
        )


class WebSearchConfigChecker:
    """Checks whether either Tavily or Linkup credentials are configured."""

    name = "web_search"
    required = False

    async def check(self, settings: Settings) -> DependencyCheckResult:
        if settings.has_secret(settings.tavily_api_key) or settings.has_secret(
            settings.linkup_api_key
        ):
            provider = "Tavily" if settings.has_secret(settings.tavily_api_key) else "Linkup"
            return DependencyCheckResult(
                name=self.name,
                state="configured",
                required=self.required,
                message=f"{provider} credentials configured",
            )
        return DependencyCheckResult(
            name=self.name,
            state="unconfigured",
            required=self.required,
            message="Missing credentials: TAVILY_API_KEY or LINKUP_API_KEY",
        )


class HealthRegistry:
    """Registry that executes registered dependency checks concurrently."""

    def __init__(self, checkers: list[DependencyChecker] | None = None) -> None:
        self._checkers: list[DependencyChecker] = list(checkers or [])

    def register(self, checker: DependencyChecker) -> None:
        self._checkers.append(checker)

    async def run_all(self, settings: Settings) -> list[DependencyCheckResult]:
        if not self._checkers:
            return []
        return list(await asyncio.gather(*(c.check(settings) for c in self._checkers)))


def build_default_health_registry(supabase_client: SupabaseClient | None = None) -> HealthRegistry:
    """Build default dependency checkers for JARVIS integrations."""
    return HealthRegistry(
        checkers=[
            SupabaseHealthChecker(supabase_client),
            CredentialConfigChecker(
                "n8n",
                required=False,
                env_check=("n8n_webhook_url",),
            ),
            CredentialConfigChecker(
                "kipps",
                required=False,
                env_check=("kipps_api_key", "kipps_workflow_webhook_url"),
            ),
            CredentialConfigChecker(
                "gemini",
                required=False,
                env_check=("gemini_api_key",),
            ),
            CredentialConfigChecker(
                "gmail",
                required=False,
                env_check=("google_client_id", "google_client_secret"),
            ),
            CredentialConfigChecker(
                "google_calendar",
                required=False,
                env_check=("google_client_id", "google_client_secret"),
            ),
            CredentialConfigChecker(
                "tavily",
                required=False,
                env_check=("tavily_api_key",),
            ),
            CredentialConfigChecker(
                "linkup",
                required=False,
                env_check=("linkup_api_key",),
            ),
            WebSearchConfigChecker(),
        ]
    )
