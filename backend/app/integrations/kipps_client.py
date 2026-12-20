import re
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import Settings
from app.observability.logger import IntegrationLogger
from app.schemas.kipps_n8n import KippsChannel

KIPPS_TEST_URL = "https://backend.kipps.ai/test/"


def normalize_phone_e164(raw: str) -> str:
    """Strip non-digits and validate basic E.164 digit length."""
    return re.sub(r"\D", "", raw)


@dataclass
class KippsDispatchResult:
    ok: bool
    configured: bool
    status_code: int | None = None
    body: Any = None
    error: str | None = None


class KippsClient:
    """Async Kipps.AI client grounded in official Kipps Developer API & Workflow Webhooks."""

    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=httpx.Timeout(10.0))
        self._log = IntegrationLogger("kipps")

    @property
    def has_api_key(self) -> bool:
        return self._settings.has_secret(self._settings.kipps_api_key)

    def webhook_url(self, channel: KippsChannel = "whatsapp") -> str:
        if channel == "voice_fallback" and self._settings.kipps_voice_webhook_url.strip():
            return self._settings.kipps_voice_webhook_url.strip()
        return self._settings.kipps_workflow_webhook_url.strip()

    async def verify_credentials(self) -> KippsDispatchResult:
        if not self.has_api_key:
            return KippsDispatchResult(
                ok=False,
                configured=False,
                error="KIPPS_API_KEY is not configured.",
            )
        api_key = self._settings.kipps_api_key.get_secret_value()
        try:
            resp = await self._client.get(
                KIPPS_TEST_URL,
                headers={"Authorization": f"Api-Key {api_key}"},
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            return KippsDispatchResult(
                ok=False,
                configured=True,
                error=f"Kipps request failed: {type(exc).__name__}",
            )
        self._log.log_call("GET /test/", status=str(resp.status_code))
        return KippsDispatchResult(
            ok=resp.is_success,
            configured=True,
            status_code=resp.status_code,
            body=resp.text[:500],
            error=None if resp.is_success else f"Kipps returned HTTP {resp.status_code}",
        )

    async def trigger_workflow(
        self,
        payload: dict[str, Any],
        *,
        channel: KippsChannel = "whatsapp",
    ) -> KippsDispatchResult:
        url = self.webhook_url(channel)
        if not self.has_api_key or not url:
            return KippsDispatchResult(
                ok=False,
                configured=False,
                error="KIPPS_API_KEY or Kipps workflow webhook URL is not configured.",
            )

        clean_phone = normalize_phone_e164(str(payload.get("phone") or ""))
        if len(clean_phone) < 8:
            return KippsDispatchResult(
                ok=False,
                configured=True,
                error="A valid phone number with country code is required.",
            )

        api_key = self._settings.kipps_api_key.get_secret_value()
        body = {**payload, "phone": f"+{clean_phone}", "channel": channel}
        try:
            resp = await self._client.post(
                url,
                headers={
                    "Authorization": f"Api-Key {api_key}",
                    "Content-Type": "application/json",
                },
                json=body,
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            return KippsDispatchResult(
                ok=False,
                configured=True,
                error=f"Kipps workflow request failed: {type(exc).__name__}",
            )

        self._log.log_call(f"POST kipps_workflow ({channel})", status=str(resp.status_code))
        parsed: Any
        try:
            parsed = resp.json()
        except ValueError:
            parsed = resp.text[:500]

        if not resp.is_success:
            return KippsDispatchResult(
                ok=False,
                configured=True,
                status_code=resp.status_code,
                body=parsed,
                error=f"Kipps workflow returned HTTP {resp.status_code}",
            )
        return KippsDispatchResult(
            ok=True,
            configured=True,
            status_code=resp.status_code,
            body=parsed,
        )

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()
