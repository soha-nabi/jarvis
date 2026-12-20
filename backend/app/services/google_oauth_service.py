import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import quote
from uuid import UUID

from app.core.config import Settings
from app.core.exceptions import ExternalServiceError, UnauthorizedError
from app.core.security import AuthenticatedUser
from app.core.webhook_security import ReplayStore
from app.integrations.google_calendar import (
    GOOGLE_SCOPES,
    GoogleOAuthClient,
    GoogleOAuthRevokedError,
)
from app.observability.logger import get_logger
from app.repositories.calendar import OAuthConnectionRepository
from app.schemas.calendar import GoogleOAuthStartResponse, GoogleOAuthStatusResponse

logger = get_logger("app.services.google_oauth")
STATE_TTL_SECONDS = 600


class GoogleOAuthService:
    """Handles Google OAuth2 authorization, signed state, token encryption, and refresh."""

    def __init__(
        self,
        settings: Settings,
        oauth_client: GoogleOAuthClient,
        oauth_repo: OAuthConnectionRepository,
        replay_store: ReplayStore,
    ) -> None:
        self._settings = settings
        self._oauth_client = oauth_client
        self._oauth_repo = oauth_repo
        self._replay_store = replay_store

    def _state_signing_key(self) -> bytes:
        for candidate in (
            self._settings.oauth_state_secret,
            self._settings.token_encryption_key,
            self._settings.google_client_secret,
        ):
            val = candidate.get_secret_value().strip()
            if val:
                return hashlib.sha256(val.encode("utf-8")).digest()
        return b"jarvis-dev-oauth-state-key"

    def _sign_state(self, owner_id: UUID) -> str:
        payload = {
            "owner_id": str(owner_id),
            "nonce": secrets.token_urlsafe(16),
            "exp": int(time.time()) + STATE_TTL_SECONDS,
        }
        raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        sig = hmac.new(self._state_signing_key(), raw, hashlib.sha256).hexdigest()
        return f"{raw.decode('ascii')}.{sig}"

    def _verify_state(self, state: str) -> UUID:
        parts = state.split(".", 1)
        if len(parts) != 2:
            raise ValueError("Malformed OAuth state")
        raw_str, sig = parts
        expected_sig = hmac.new(
            self._state_signing_key(), raw_str.encode("ascii"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            raise ValueError("Invalid OAuth state signature")

        data = json.loads(base64.urlsafe_b64decode(raw_str.encode("ascii")).decode("utf-8"))
        exp = int(data.get("exp", 0))
        if exp < int(time.time()):
            raise ValueError("Expired OAuth state")
        nonce = str(data.get("nonce", "")).strip()
        if not nonce:
            raise ValueError("Missing OAuth state nonce")
        if self._replay_store.seen_or_record(
            f"google_oauth_state:{nonce}", STATE_TTL_SECONDS
        ):
            raise ValueError("Replayed OAuth state")
        return UUID(str(data["owner_id"]))

    def start_oauth(
        self,
        user: AuthenticatedUser,
        *,
        fallback_base_url: str = "",
    ) -> GoogleOAuthStartResponse:
        if not self._oauth_client.is_configured:
            return GoogleOAuthStartResponse(configured=False)
        redirect_uri = self._oauth_client.resolve_redirect_uri(fallback_base_url)
        state = self._sign_state(user.user_id)
        url = self._oauth_client.build_authorization_url(state=state, redirect_uri=redirect_uri)
        return GoogleOAuthStartResponse(
            configured=True,
            authorization_url=url,
            redirect_uri=redirect_uri,
        )

    async def handle_callback(
        self,
        *,
        code: str | None,
        state: str | None,
        error: str | None = None,
        fallback_base_url: str = "",
    ) -> str:
        app_url = self._settings.app_url.rstrip("/")
        if error:
            return f"{app_url}?oauth_error={quote(error)}"
        if not code or not state:
            return f"{app_url}?oauth_error=missing_code"
        if not self._oauth_client.is_configured:
            return f"{app_url}?oauth_error=missing_config"

        try:
            owner_id = self._verify_state(state)
        except Exception:
            logger.warning("google_oauth_invalid_state")
            return f"{app_url}?oauth_error=invalid_state"

        redirect_uri = self._oauth_client.resolve_redirect_uri(fallback_base_url)
        try:
            tokens = await self._oauth_client.exchange_code(code, redirect_uri)
            access_token = str(tokens.get("access_token") or "")
            if not access_token:
                return f"{app_url}?oauth_error=missing_access_token"
            refresh_token = tokens.get("refresh_token")
            expires_in = int(tokens.get("expires_in", 3600))
            expires_at = (datetime.now(UTC) + timedelta(seconds=expires_in)).isoformat()
            scopes = str(tokens.get("scope") or " ".join(GOOGLE_SCOPES)).split()

            userinfo = await self._oauth_client.fetch_userinfo(access_token)
            google_email = userinfo.get("email")

            await self._oauth_repo.upsert_google_connection(
                owner_id,
                google_email=google_email,
                scopes=scopes,
                access_token=access_token,
                refresh_token=str(refresh_token) if refresh_token else None,
                expires_at=expires_at,
            )
            await self._oauth_repo.update_integration_status(
                owner_id,
                connected=True,
                account_label=google_email,
                scopes=scopes,
                last_error=None,
            )
            logger.info("google_oauth_connected", extra={"user_id": str(owner_id)})
            return f"{app_url}?oauth=google_connected"
        except ExternalServiceError:
            logger.warning("google_oauth_exchange_failed", extra={"user_id": str(owner_id)})
            return f"{app_url}?oauth_error=token_exchange_failed"

    async def get_valid_access_token(
        self,
        owner_id: UUID,
        *,
        force_refresh: bool = False,
    ) -> str | None:
        conn = await self._oauth_repo.get_google_connection(owner_id)
        if conn is None:
            return None

        needs_refresh = force_refresh or not conn.access_token
        if not needs_refresh and conn.expires_at:
            try:
                exp = datetime.fromisoformat(conn.expires_at.replace("Z", "+00:00"))
                if exp <= datetime.now(UTC) + timedelta(seconds=60):
                    needs_refresh = True
            except ValueError:
                needs_refresh = True

        if not needs_refresh and conn.access_token:
            return conn.access_token

        if not conn.refresh_token:
            await self._mark_disconnected(owner_id, conn.google_email, "Missing refresh token")
            raise UnauthorizedError(
                "Google authorization expired. Please reconnect Google Calendar."
            )

        try:
            refreshed = await self._oauth_client.refresh_access_token(conn.refresh_token)
        except GoogleOAuthRevokedError as exc:
            await self._mark_disconnected(owner_id, conn.google_email, "Google permission revoked")
            raise UnauthorizedError(
                "Google authorization expired or was revoked. Please reconnect Google Calendar."
            ) from exc

        new_access = str(refreshed.get("access_token") or "")
        if not new_access:
            raise ExternalServiceError("GoogleOAuth", "Refresh response missing access_token")
        expires_in = int(refreshed.get("expires_in", 3600))
        new_expires_at = (datetime.now(UTC) + timedelta(seconds=expires_in)).isoformat()
        scopes = str(refreshed.get("scope") or "").split() or conn.scopes or GOOGLE_SCOPES

        await self._oauth_repo.upsert_google_connection(
            owner_id,
            google_email=conn.google_email,
            scopes=scopes,
            access_token=new_access,
            refresh_token=None,
            expires_at=new_expires_at,
        )
        return new_access

    async def _mark_disconnected(
        self, owner_id: UUID, account_label: str | None, reason: str
    ) -> None:
        await self._oauth_repo.update_integration_status(
            owner_id,
            connected=False,
            account_label=account_label,
            scopes=[],
            last_error=reason,
        )

    async def get_status(self, user: AuthenticatedUser) -> GoogleOAuthStatusResponse:
        status_row = await self._oauth_repo.get_integration_status(user.user_id, "google_calendar")
        conn = await self._oauth_repo.get_google_connection(user.user_id)
        if not status_row and not conn:
            return GoogleOAuthStatusResponse(connected=False)
        return GoogleOAuthStatusResponse(
            connected=bool(status_row.get("connected")) if status_row else bool(conn),
            account_label=(
                status_row.get("account_label")
                if status_row
                else (conn.google_email if conn else None)
            ),
            scopes=(
                list(status_row.get("scopes") or [])
                if status_row
                else (conn.scopes if conn else [])
            ),
            expires_at=conn.expires_at if conn else None,
            last_error=status_row.get("last_error") if status_row else None,
        )

    async def disconnect(self, user: AuthenticatedUser) -> None:
        await self._oauth_repo.delete_google_connection(user.user_id)
        await self._oauth_repo.update_integration_status(
            user.user_id,
            connected=False,
            account_label=None,
            scopes=[],
            last_error=None,
        )
