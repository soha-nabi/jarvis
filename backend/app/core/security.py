import time
from typing import Any
from uuid import UUID

import httpx
import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.core.exceptions import UnauthorizedError
from app.observability.logger import get_logger

security_logger = get_logger("app.security.auth")
bearer_scheme = HTTPBearer(auto_error=False)


class AuthenticatedUser(BaseModel):
    """Verified user identity derived exclusively from a validated Supabase JWT."""

    user_id: UUID
    email: str | None = None
    role: str = "authenticated"
    app_metadata: dict[str, Any] = Field(default_factory=dict)
    session_id: str | None = None
    aal: str | None = None


class SupabaseJWTVerifier:
    """Verifies Supabase Auth JWTs via JWKS (ES256/RS256) or optional HS256 secret."""

    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._client = http_client
        self._jwks_cache: dict[str, Any] = {}
        self._jwks_fetched_at: float = 0.0

    async def _fetch_jwks(self, force_refresh: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        if (
            not force_refresh
            and self._jwks_cache
            and (now - self._jwks_fetched_at) < self._settings.supabase_jwks_cache_ttl_seconds
        ):
            return self._jwks_cache

        jwks_url = self._settings.supabase_jwks_url
        if not jwks_url:
            raise UnauthorizedError("Authentication provider is not configured")

        try:
            if self._client is not None:
                resp = await self._client.get(jwks_url)
            else:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(self._settings.supabase_timeout_seconds)
                ) as client:
                    resp = await client.get(jwks_url)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            security_logger.error("jwks_fetch_failed", extra={"error": type(exc).__name__})
            raise UnauthorizedError("Unable to verify token signing keys") from exc

        if resp.status_code != 200:
            security_logger.error("jwks_http_error", extra={"status_code": resp.status_code})
            raise UnauthorizedError("Unable to retrieve token signing keys")

        data = resp.json()
        keys_by_kid: dict[str, Any] = {}
        for jwk_dict in data.get("keys", []):
            kid = jwk_dict.get("kid")
            if kid:
                keys_by_kid[str(kid)] = jwt.PyJWK.from_dict(jwk_dict).key

        self._jwks_cache = keys_by_kid
        self._jwks_fetched_at = now
        return keys_by_kid

    async def verify_token(self, token: str) -> AuthenticatedUser:
        """Validate JWT signature, algorithm, issuer, audience, and expiration."""
        if not token or token.count(".") != 2:
            security_logger.warning("jwt_malformed")
            raise UnauthorizedError("Invalid authentication token")

        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            security_logger.warning("jwt_header_invalid")
            raise UnauthorizedError("Invalid authentication token") from exc

        alg = str(header.get("alg", ""))
        allowed_algs = [a for a in self._settings.supabase_jwt_algorithms if a.lower() != "none"]
        if not alg or alg not in allowed_algs:
            security_logger.warning("jwt_unsupported_algorithm", extra={"alg": alg})
            raise UnauthorizedError("Unsupported token signing algorithm")

        key: Any
        if alg.startswith("HS"):
            if not self._settings.has_secret(self._settings.supabase_jwt_secret):
                security_logger.warning("jwt_hs_secret_missing")
                raise UnauthorizedError("Symmetric JWT verification is not configured")
            key = self._settings.supabase_jwt_secret.get_secret_value()
        else:
            kid = str(header.get("kid", ""))
            keys = await self._fetch_jwks()
            key = keys.get(kid)
            if key is None:
                keys = await self._fetch_jwks(force_refresh=True)
                key = keys.get(kid)
            if key is None:
                security_logger.warning("jwt_unknown_kid", extra={"kid": kid})
                raise UnauthorizedError("Unknown token signing key")

        issuer = self._settings.supabase_issuer
        if not issuer:
            raise UnauthorizedError("Authentication issuer is not configured")

        try:
            claims = jwt.decode(
                token,
                key=key,
                algorithms=[alg],
                audience=self._settings.supabase_jwt_audience,
                issuer=issuer,
                leeway=5,
                options={"require": ["exp", "sub", "iss", "aud"]},
            )
        except jwt.ExpiredSignatureError as exc:
            security_logger.warning("jwt_expired")
            raise UnauthorizedError("Authentication token has expired") from exc
        except jwt.InvalidIssuerError as exc:
            security_logger.warning("jwt_invalid_issuer")
            raise UnauthorizedError("Invalid token issuer") from exc
        except jwt.InvalidAudienceError as exc:
            security_logger.warning("jwt_invalid_audience")
            raise UnauthorizedError("Invalid token audience") from exc
        except jwt.PyJWTError as exc:
            security_logger.warning("jwt_verification_failed")
            raise UnauthorizedError("Invalid authentication token") from exc

        try:
            user_id = UUID(str(claims["sub"]))
        except ValueError as exc:
            security_logger.warning("jwt_invalid_subject")
            raise UnauthorizedError("Invalid user identifier in token") from exc

        # Authorization metadata must come from app_metadata, never user_metadata
        app_metadata = claims.get("app_metadata")
        if not isinstance(app_metadata, dict):
            app_metadata = {}

        user = AuthenticatedUser(
            user_id=user_id,
            email=claims.get("email"),
            role=str(claims.get("role") or "authenticated"),
            app_metadata=app_metadata,
            session_id=claims.get("session_id"),
            aal=claims.get("aal"),
        )
        security_logger.info(
            "jwt_verified",
            extra={"user_id": str(user.user_id), "role": user.role, "alg": alg},
        )
        return user


def get_jwt_verifier(request: Request) -> SupabaseJWTVerifier:
    """Resolve app-scoped JWT verifier or construct one from settings."""
    verifier = getattr(request.app.state, "jwt_verifier", None)
    if isinstance(verifier, SupabaseJWTVerifier):
        return verifier
    return SupabaseJWTVerifier(get_settings())


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),  # noqa: B008
    verifier: SupabaseJWTVerifier = Depends(get_jwt_verifier),  # noqa: B008
) -> AuthenticatedUser:
    """Extract Bearer token and verify authenticated user identity."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        security_logger.warning("auth_missing_bearer")
        raise UnauthorizedError("Bearer authentication token required")

    return await verifier.verify_token(credentials.credentials)


def get_raw_bearer_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),  # noqa: B008
) -> str:
    """Return validated Bearer token string for RLS-scoped Supabase PostgREST forwarding."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Bearer authentication token required")
    return credentials.credentials
