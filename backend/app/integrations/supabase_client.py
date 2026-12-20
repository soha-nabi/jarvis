import asyncio
import time
from typing import Any

import httpx

from app.core.config import Settings
from app.core.exceptions import ExternalServiceError
from app.observability.logger import IntegrationLogger, get_logger

logger = get_logger("app.integrations.supabase")


class SupabaseClient:
    """Async Supabase REST/Auth gateway with timeouts, retries, and RLS support."""

    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(
            timeout=httpx.Timeout(settings.supabase_timeout_seconds)
        )
        self._integration_log = IntegrationLogger("supabase")

    @property
    def is_configured(self) -> bool:
        return bool(
            self._settings.supabase_url
            and self._settings.has_secret(self._settings.supabase_anon_key)
        )

    @property
    def has_service_role(self) -> bool:
        return bool(
            self._settings.supabase_url
            and self._settings.has_secret(self._settings.supabase_service_role_key)
        )

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    def _build_headers(
        self,
        *,
        user_jwt: str | None = None,
        use_service_role: bool = False,
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, str]:
        # Server-side callers that act for a resolved owner (the Kipps WhatsApp
        # webhook, the n8n action webhook) have no user JWT. Without one the
        # anon key is rejected by every RLS policy, so use the service role and
        # rely on the explicit owner_id filters those repositories apply.
        if use_service_role or (not user_jwt and self.has_service_role):
            if not self.has_service_role:
                raise ExternalServiceError("Supabase", "Service role key is not configured")
            api_key = self._settings.supabase_service_role_key.get_secret_value()
            bearer = api_key
        else:
            if not self.is_configured:
                raise ExternalServiceError("Supabase", "Supabase URL or anon key is not configured")
            api_key = self._settings.supabase_anon_key.get_secret_value()
            bearer = user_jwt or api_key

        headers = {
            "apikey": api_key,
            "Authorization": f"Bearer {bearer}",
            "Content-Type": "application/json",
        }
        if extra_headers:
            headers.update(extra_headers)
        return headers

    async def request(
        self,
        method: str,
        path: str,
        *,
        user_jwt: str | None = None,
        use_service_role: bool = False,
        params: dict[str, str] | None = None,
        json_body: Any = None,
        extra_headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        """Execute an async request against Supabase with controlled retries."""
        if not self._settings.supabase_url:
            raise ExternalServiceError("Supabase", "SUPABASE_URL is not configured")

        url = f"{self._settings.supabase_url}{path}"
        headers = self._build_headers(
            user_jwt=user_jwt,
            use_service_role=use_service_role,
            extra_headers=extra_headers,
        )

        max_attempts = max(1, self._settings.supabase_max_retries + 1)
        last_exc: Exception | None = None
        started = time.perf_counter()

        for attempt in range(1, max_attempts + 1):
            try:
                response = await self._client.request(
                    method=method,
                    url=url,
                    headers=headers,
                    params=params,
                    json=json_body,
                )
                duration_ms = (time.perf_counter() - started) * 1000
                if response.status_code >= 500 and attempt < max_attempts:
                    await asyncio.sleep(0.1 * attempt)
                    continue

                self._integration_log.log_call(
                    f"{method} {path}",
                    status=str(response.status_code),
                    duration_ms=duration_ms,
                )
                return response
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                logger.warning(
                    "supabase_connection_retry",
                    extra={"attempt": attempt, "max_attempts": max_attempts, "path": path},
                )
                if attempt < max_attempts:
                    await asyncio.sleep(0.1 * attempt)

        logger.error("supabase_connection_failed", extra={"path": path})
        raise ExternalServiceError(
            "Supabase",
            "Database connection failed after retries",
            details={
                "path": path,
                "error_type": type(last_exc).__name__ if last_exc else "unknown",
            },
        )

    async def check_connection(self) -> tuple[bool, str]:
        """Non-destructive check against Supabase Auth settings endpoint."""
        if not self.is_configured:
            return False, "Missing credentials: SUPABASE_URL or SUPABASE_ANON_KEY"
        try:
            response = await self.request("GET", "/auth/v1/settings")
            if response.status_code == 200:
                return True, "Connected to Supabase Auth & REST API"
            return False, f"Supabase returned HTTP {response.status_code}"
        except ExternalServiceError as exc:
            return False, exc.message
