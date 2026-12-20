from typing import Any

import httpx

from app.core.config import Settings
from app.observability.logger import IntegrationLogger


class N8nClient:
    """Async client for triggering existing JARVIS Action Webhook / Route by Action."""

    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=httpx.Timeout(10.0))
        self._log = IntegrationLogger("n8n")

    @property
    def is_configured(self) -> bool:
        return bool(self._settings.n8n_webhook_url.strip())

    async def trigger_action(self, action: str, payload: dict[str, Any]) -> bool:
        if not self.is_configured:
            return False
        headers = {"Content-Type": "application/json"}
        if self._settings.has_secret(self._settings.n8n_webhook_secret):
            headers["x-n8n-secret"] = self._settings.n8n_webhook_secret.get_secret_value()
        if self._settings.has_secret(self._settings.n8n_api_key):
            headers["X-N8N-API-KEY"] = self._settings.n8n_api_key.get_secret_value()

        try:
            resp = await self._client.post(
                self._settings.n8n_webhook_url.strip(),
                headers=headers,
                json={"action": action, **payload},
            )
            self._log.log_call(f"POST n8n ({action})", status=str(resp.status_code))
            return resp.is_success
        except (httpx.TimeoutException, httpx.TransportError):
            self._log.log_call(f"POST n8n ({action})", status="transport_error")
            return False

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()
