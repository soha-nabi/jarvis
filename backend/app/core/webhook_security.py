import hashlib
import hmac
import time
from collections import deque
from typing import Protocol

from fastapi import Request

from app.core.config import Settings
from app.core.exceptions import AppError, BadRequestError, UnauthorizedError
from app.observability.logger import get_logger

security_logger = get_logger("app.security.webhook")


class DuplicateWebhookError(AppError):
    """Raised when a webhook event ID or idempotency key has already been processed."""

    def __init__(self, message: str = "Duplicate or replayed webhook request") -> None:
        super().__init__(message, status_code=409, code="duplicate_request")


class ReplayStore(Protocol):
    """Interface for webhook replay & idempotency tracking."""

    def seen_or_record(self, key: str, ttl_seconds: int) -> bool: ...


class InMemoryReplayStore:
    """Bounded in-memory TTL store for single-instance replay/idempotency protection."""

    def __init__(self, max_entries: int = 5000) -> None:
        self._max_entries = max_entries
        self._entries: dict[str, float] = {}
        self._order: deque[str] = deque()

    def seen_or_record(self, key: str, ttl_seconds: int) -> bool:
        now = time.monotonic()
        while self._order and self._entries.get(self._order[0], 0.0) <= now:
            expired_key = self._order.popleft()
            self._entries.pop(expired_key, None)

        if key in self._entries and self._entries[key] > now:
            return True

        if len(self._order) >= self._max_entries:
            oldest = self._order.popleft()
            self._entries.pop(oldest, None)

        self._entries[key] = now + max(1, ttl_seconds)
        self._order.append(key)
        return False


def constant_time_compare(provided: str, expected: str) -> bool:
    """Constant-time comparison for shared secrets."""
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def verify_shared_secret(
    provided: str | None,
    expected: str,
    *,
    provider: str,
) -> None:
    """Verify a shared webhook secret using constant-time comparison."""
    if not expected.strip():
        security_logger.error("webhook_secret_unconfigured", extra={"provider": provider})
        raise UnauthorizedError(f"{provider} webhook authentication is not configured")

    if not provided or not constant_time_compare(provided.strip(), expected.strip()):
        security_logger.warning("webhook_invalid_secret", extra={"provider": provider})
        raise UnauthorizedError(f"Invalid {provider} webhook credentials")


async def verify_replay_and_idempotency(
    request: Request,
    store: ReplayStore,
    settings: Settings,
    *,
    provider: str,
    timestamp_header: str = "X-Webhook-Timestamp",
    idempotency_header: str = "X-Idempotency-Key",
    derive_key_from_body: bool = True,
) -> str | None:
    """Validate timestamp freshness and reject duplicate or replayed webhook deliveries.

    The timestamp check can only run when the sender supplies one. Replay protection
    never depends on that header: when no idempotency key is sent, the key is derived
    from the request body, so a byte-identical redelivery inside the replay window is
    still rejected. Without this fallback the checks silently skipped for any sender
    that omitted the headers, which made replay protection opt-in for the sender.

    ``derive_key_from_body`` exists for callers whose identical payloads are legitimate
    repeats rather than replays, such as a scheduler that posts the same trigger body on
    every run. Those callers still honour an explicit idempotency key.
    """
    ts_raw = request.headers.get(timestamp_header)
    if ts_raw is not None:
        try:
            ts_val = int(ts_raw.strip())
        except ValueError as exc:
            security_logger.warning("webhook_invalid_timestamp", extra={"provider": provider})
            raise BadRequestError("Invalid webhook timestamp header") from exc

        now_epoch = int(time.time())
        if abs(now_epoch - ts_val) > settings.webhook_replay_window_seconds:
            security_logger.warning("webhook_timestamp_expired", extra={"provider": provider})
            raise UnauthorizedError("Webhook timestamp outside allowed replay window")

    idem_key = request.headers.get(idempotency_header) or request.headers.get("X-Request-Id")
    if not idem_key and derive_key_from_body:
        idem_key = hashlib.sha256(await request.body()).hexdigest()
    if not idem_key:
        return None

    scoped_key = f"{provider}:{idem_key.strip()}"
    if store.seen_or_record(scoped_key, settings.webhook_replay_window_seconds):
        security_logger.warning(
            "webhook_replay_rejected",
            extra={"provider": provider, "idempotency_key": idem_key.strip()},
        )
        raise DuplicateWebhookError()
    return idem_key.strip()


async def verify_kipps_webhook(
    request: Request,
    settings: Settings,
    store: ReplayStore,
    *,
    derive_key_from_body: bool = True,
) -> str | None:
    """Authenticate Kipps.AI inbound API Function webhook (`x-kipps-secret`)."""
    verify_shared_secret(
        request.headers.get("x-kipps-secret"),
        settings.kipps_webhook_secret.get_secret_value(),
        provider="Kipps",
    )
    return await verify_replay_and_idempotency(
        request,
        store,
        settings,
        provider="kipps",
        derive_key_from_body=derive_key_from_body,
    )


async def verify_n8n_webhook(
    request: Request,
    settings: Settings,
    store: ReplayStore,
    *,
    derive_key_from_body: bool = True,
) -> str | None:
    """Authenticate n8n inbound webhook (`x-n8n-secret` or `Authorization: Bearer`)."""
    header_secret = request.headers.get("x-n8n-secret")
    if not header_secret:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            header_secret = auth[7:].strip()

    verify_shared_secret(
        header_secret,
        settings.n8n_webhook_secret.get_secret_value(),
        provider="n8n",
    )
    return await verify_replay_and_idempotency(
        request,
        store,
        settings,
        provider="n8n",
        derive_key_from_body=derive_key_from_body,
    )

