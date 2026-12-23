import asyncio
import ipaddress
from typing import Any, Literal, Protocol
from urllib.parse import urlparse

import httpx

from app.core.config import Settings
from app.core.exceptions import BadRequestError
from app.observability.logger import IntegrationLogger
from app.schemas.web_intelligence import SearchHit

TAVILY_SEARCH_URL = "https://api.tavily.com/search"
LINKUP_SEARCH_URL = "https://api.linkup.so/v1/search"
_BLOCKED_HOSTS = {"localhost", "localhost.localdomain", "metadata.google.internal"}


class SearchProviderError(Exception):
    """Raised when a search provider fails, times out, or hits rate limits."""

    def __init__(self, provider: str, message: str, *, rate_limited: bool = False) -> None:
        super().__init__(message)
        self.provider = provider
        self.message = message
        self.rate_limited = rate_limited


def validate_safe_external_url(raw_url: str) -> str:
    """Validate HTTP/HTTPS URL and block private, loopback, or metadata SSRF targets."""
    cleaned = raw_url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise BadRequestError("URL must be a valid http or https address")

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname or hostname in _BLOCKED_HOSTS or hostname.endswith((".local", ".internal")):
        raise BadRequestError("Blocked internal or local URL")

    try:
        ip = ipaddress.ip_address(hostname)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise BadRequestError("Blocked non-public IP address")
    except ValueError:
        # Hostname is a DNS name, not an IP literal.
        pass

    return cleaned


def _try_safe_url(raw_url: object) -> str | None:
    if not isinstance(raw_url, str) or not raw_url.strip():
        return None
    try:
        return validate_safe_external_url(raw_url)
    except BadRequestError:
        return None


class SearchProvider(Protocol):
    """Strategy interface for web search providers."""

    provider_name: Literal["tavily", "linkup"]

    @property
    def is_configured(self) -> bool: ...

    async def search(
        self,
        query: str,
        *,
        max_results: int = 6,
        search_depth: str = "basic",
    ) -> list[SearchHit]: ...


class TavilySearchProvider:
    """Primary web search strategy using Tavily API."""

    provider_name: Literal["tavily", "linkup"] = "tavily"

    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=httpx.Timeout(10.0))
        self._log = IntegrationLogger("tavily")

    @property
    def is_configured(self) -> bool:
        return self._settings.has_secret(self._settings.tavily_api_key)

    async def search(
        self,
        query: str,
        *,
        max_results: int = 6,
        search_depth: str = "basic",
    ) -> list[SearchHit]:
        if not self.is_configured:
            raise SearchProviderError("tavily", "TAVILY_API_KEY is not configured")

        api_key = self._settings.tavily_api_key.get_secret_value()
        resp: httpx.Response | None = None
        for attempt in range(2):
            try:
                resp = await self._client.post(
                    self._settings.tavily_search_url or TAVILY_SEARCH_URL,
                    json={
                        "api_key": api_key,
                        "query": query,
                        "search_depth": search_depth,
                        "max_results": max_results,
                    },
                )
                if resp.status_code >= 500 and attempt == 0:
                    await asyncio.sleep(0.1)
                    continue
                break
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                if attempt == 0:
                    await asyncio.sleep(0.1)
                    continue
                raise SearchProviderError(
                    "tavily", f"Tavily request failed: {type(exc).__name__}"
                ) from exc

        assert resp is not None
        self._log.log_call("POST /search", status=str(resp.status_code))
        if resp.status_code == 429:
            raise SearchProviderError("tavily", "Tavily rate limit exceeded", rate_limited=True)
        if resp.status_code != 200:
            raise SearchProviderError("tavily", f"Tavily returned HTTP {resp.status_code}")

        try:
            payload: Any = resp.json()
            raw_results = payload.get("results") if isinstance(payload, dict) else None
            if not isinstance(raw_results, list):
                raise SearchProviderError("tavily", "Malformed Tavily response")
        except ValueError as exc:
            raise SearchProviderError("tavily", "Invalid JSON from Tavily") from exc

        hits: list[SearchHit] = []
        for item in raw_results:
            if not isinstance(item, dict):
                continue
            safe_url = _try_safe_url(item.get("url"))
            if not safe_url:
                continue
            score = item.get("score")
            hits.append(
                SearchHit(
                    title=str(item.get("title") or query)[:300],
                    url=safe_url,
                    snippet=str(item.get("content") or "")[:1000],
                    score=float(score) if isinstance(score, (int, float)) else None,
                    provider="tavily",
                )
            )
        return hits[:max_results]

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()


class LinkupSearchProvider:
    """Fallback web search strategy using Linkup API."""

    provider_name: Literal["tavily", "linkup"] = "linkup"

    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=httpx.Timeout(10.0))
        self._log = IntegrationLogger("linkup")

    @property
    def is_configured(self) -> bool:
        return self._settings.has_secret(self._settings.linkup_api_key)

    async def search(
        self,
        query: str,
        *,
        max_results: int = 6,
        search_depth: str = "basic",
    ) -> list[SearchHit]:
        if not self.is_configured:
            raise SearchProviderError("linkup", "LINKUP_API_KEY is not configured")

        api_key = self._settings.linkup_api_key.get_secret_value()
        depth = "deep" if search_depth == "advanced" else "standard"
        resp: httpx.Response | None = None
        for attempt in range(2):
            try:
                resp = await self._client.post(
                    self._settings.linkup_search_url or LINKUP_SEARCH_URL,
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={"q": query, "depth": depth, "outputType": "searchResults"},
                )
                if resp.status_code >= 500 and attempt == 0:
                    await asyncio.sleep(0.1)
                    continue
                break
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                if attempt == 0:
                    await asyncio.sleep(0.1)
                    continue
                raise SearchProviderError(
                    "linkup", f"Linkup request failed: {type(exc).__name__}"
                ) from exc

        assert resp is not None
        self._log.log_call("POST /v1/search", status=str(resp.status_code))
        if resp.status_code == 429:
            raise SearchProviderError("linkup", "Linkup rate limit exceeded", rate_limited=True)
        if resp.status_code != 200:
            raise SearchProviderError("linkup", f"Linkup returned HTTP {resp.status_code}")

        try:
            payload: Any = resp.json()
            raw_results = payload.get("results") if isinstance(payload, dict) else None
            if not isinstance(raw_results, list):
                raise SearchProviderError("linkup", "Malformed Linkup response")
        except ValueError as exc:
            raise SearchProviderError("linkup", "Invalid JSON from Linkup") from exc

        hits: list[SearchHit] = []
        for item in raw_results:
            if not isinstance(item, dict):
                continue
            safe_url = _try_safe_url(item.get("url"))
            if not safe_url:
                continue
            hits.append(
                SearchHit(
                    title=str(item.get("name") or item.get("title") or query)[:300],
                    url=safe_url,
                    snippet=str(item.get("content") or "")[:1000],
                    score=None,
                    provider="linkup",
                )
            )
        return hits[:max_results]

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()
