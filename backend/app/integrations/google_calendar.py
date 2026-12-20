from typing import Any
from urllib.parse import urlencode

import httpx

from app.core.config import Settings
from app.core.exceptions import ExternalServiceError
from app.observability.logger import IntegrationLogger

GOOGLE_OAUTH_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
GOOGLE_CALENDAR_EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.send",
]


class GoogleTokenExpiredError(Exception):
    """Raised when Google rejects an access token with HTTP 401."""


class GoogleOAuthRevokedError(Exception):
    """Raised when a refresh token is rejected/revoked by Google (invalid_grant)."""


class GoogleOAuthClient:
    """Async Google OAuth2 client for authorization, token exchange, and refresh."""

    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=httpx.Timeout(10.0))
        self._log = IntegrationLogger("google_oauth")

    @property
    def is_configured(self) -> bool:
        return bool(
            self._settings.google_client_id.strip()
            and self._settings.has_secret(self._settings.google_client_secret)
        )

    def resolve_redirect_uri(self, fallback_base_url: str = "") -> str:
        if self._settings.google_redirect_uri.strip():
            return self._settings.google_redirect_uri.strip()
        if fallback_base_url:
            return f"{fallback_base_url.rstrip('/')}/api/v1/oauth/google/callback"
        return "http://localhost:8000/api/v1/oauth/google/callback"

    def build_authorization_url(self, state: str, redirect_uri: str) -> str:
        if not self.is_configured:
            raise ExternalServiceError("GoogleOAuth", "Google OAuth credentials are not configured")
        params = urlencode(
            {
                "client_id": self._settings.google_client_id.strip(),
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": " ".join(GOOGLE_SCOPES),
                "access_type": "offline",
                "prompt": "consent",
                "include_granted_scopes": "true",
                "state": state,
            }
        )
        return f"{GOOGLE_OAUTH_AUTH_URL}?{params}"

    async def exchange_code(self, code: str, redirect_uri: str) -> dict[str, Any]:
        if not self.is_configured:
            raise ExternalServiceError("GoogleOAuth", "Google OAuth credentials are not configured")
        try:
            resp = await self._client.post(
                GOOGLE_OAUTH_TOKEN_URL,
                data={
                    "code": code,
                    "client_id": self._settings.google_client_id.strip(),
                    "client_secret": self._settings.google_client_secret.get_secret_value(),
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise ExternalServiceError(
                "GoogleOAuth", f"Token exchange failed: {type(exc).__name__}"
            ) from exc

        self._log.log_call("POST /oauth2/token (exchange)", status=str(resp.status_code))
        if resp.status_code != 200:
            raise ExternalServiceError(
                "GoogleOAuth", f"Token exchange rejected ({resp.status_code})"
            )
        return dict(resp.json())

    async def refresh_access_token(self, refresh_token: str) -> dict[str, Any]:
        if not self.is_configured:
            raise ExternalServiceError("GoogleOAuth", "Google OAuth credentials are not configured")
        try:
            resp = await self._client.post(
                GOOGLE_OAUTH_TOKEN_URL,
                data={
                    "refresh_token": refresh_token,
                    "client_id": self._settings.google_client_id.strip(),
                    "client_secret": self._settings.google_client_secret.get_secret_value(),
                    "grant_type": "refresh_token",
                },
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise ExternalServiceError(
                "GoogleOAuth", f"Token refresh failed: {type(exc).__name__}"
            ) from exc

        self._log.log_call("POST /oauth2/token (refresh)", status=str(resp.status_code))
        if resp.status_code in (400, 401):
            is_json = resp.headers.get("content-type", "").startswith("application/json")
            body = resp.json() if is_json else {}
            if body.get("error") == "invalid_grant" or resp.status_code == 401:
                raise GoogleOAuthRevokedError("Google refresh token expired or revoked")
        if resp.status_code != 200:
            raise ExternalServiceError(
                "GoogleOAuth", f"Token refresh failed ({resp.status_code})"
            )
        return dict(resp.json())

    async def fetch_userinfo(self, access_token: str) -> dict[str, Any]:
        try:
            resp = await self._client.get(
                GOOGLE_USERINFO_URL,
                headers={"Authorization": f"Bearer {access_token}"},
            )
        except (httpx.TimeoutException, httpx.TransportError):
            return {}
        if resp.status_code != 200:
            return {}
        return dict(resp.json())

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()


class GoogleCalendarClient:
    """Async Google Calendar REST v3 client."""

    def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=httpx.Timeout(10.0))
        self._log = IntegrationLogger("google_calendar")

    async def _request(
        self,
        method: str,
        url: str,
        access_token: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> httpx.Response:
        try:
            resp = await self._client.request(
                method,
                url,
                headers={"Authorization": f"Bearer {access_token}"},
                params=params,
                json=json_body,
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise ExternalServiceError(
                "GoogleCalendar", f"Request failed: {type(exc).__name__}"
            ) from exc

        self._log.log_call(f"{method} {url}", status=str(resp.status_code))
        if resp.status_code == 401:
            raise GoogleTokenExpiredError("Google access token expired")
        return resp

    async def list_events(
        self,
        access_token: str,
        *,
        time_min: str,
        time_max: str,
        max_results: int = 50,
    ) -> list[dict[str, Any]]:
        resp = await self._request(
            "GET",
            GOOGLE_CALENDAR_EVENTS_URL,
            access_token,
            params={
                "singleEvents": "true",
                "orderBy": "startTime",
                "timeMin": time_min,
                "timeMax": time_max,
                "maxResults": max_results,
            },
        )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "GoogleCalendar", f"Failed to list events ({resp.status_code})"
            )
        items = resp.json().get("items", [])
        return list(items) if isinstance(items, list) else []

    async def create_event(
        self,
        access_token: str,
        *,
        summary: str,
        description: str | None,
        start_at: str,
        end_at: str,
        timezone: str,
    ) -> dict[str, Any]:
        resp = await self._request(
            "POST",
            GOOGLE_CALENDAR_EVENTS_URL,
            access_token,
            json_body={
                "summary": summary,
                "description": description or "Scheduled by JARVIS",
                "start": {"dateTime": start_at, "timeZone": timezone},
                "end": {"dateTime": end_at, "timeZone": timezone},
            },
        )
        if resp.status_code not in (200, 201):
            raise ExternalServiceError(
                "GoogleCalendar", f"Failed to create event ({resp.status_code})"
            )
        return dict(resp.json())

    async def update_event(
        self,
        access_token: str,
        external_event_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        resp = await self._request(
            "PATCH",
            f"{GOOGLE_CALENDAR_EVENTS_URL}/{external_event_id}",
            access_token,
            json_body=payload,
        )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "GoogleCalendar", f"Failed to update event ({resp.status_code})"
            )
        return dict(resp.json())

    async def delete_event(self, access_token: str, external_event_id: str) -> None:
        resp = await self._request(
            "DELETE",
            f"{GOOGLE_CALENDAR_EVENTS_URL}/{external_event_id}",
            access_token,
        )
        if resp.status_code not in (200, 204, 404, 410):
            raise ExternalServiceError(
                "GoogleCalendar", f"Failed to delete event ({resp.status_code})"
            )

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()
