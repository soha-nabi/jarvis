import time
from collections import deque

from fastapi import Request

from app.core.exceptions import AppError
from app.observability.logger import get_logger

rate_logger = get_logger("app.security.ratelimit")


class RateLimitExceededError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "Rate limit exceeded. Please retry shortly.",
            status_code=429,
            code="rate_limit_exceeded",
        )


class SlidingWindowRateLimiter:
    """In-memory per-key sliding-window rate limiter (use Redis in multi-replica prod)."""

    def __init__(self, max_requests: int = 120, window_seconds: int = 60) -> None:
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = {}

    def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self._window_seconds
        bucket = self._buckets.setdefault(key, deque())
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self._max_requests:
            rate_logger.warning("rate_limit_exceeded", extra={"key": key})
            raise RateLimitExceededError()
        bucket.append(now)


def client_ip_key(request: Request) -> str:
    """Return the caller address taken from the ASGI scope.

    Client-supplied forwarding headers are deliberately ignored here: anyone can set
    ``X-Forwarded-For``, and rotating it hands every request a fresh rate-limit bucket.
    Behind a proxy the real address is applied by the ASGI server before the request
    reaches this function (uvicorn ``--proxy-headers --forwarded-allow-ips=...``
    rewrites ``scope["client"]``), which keeps the trust decision on the server side
    where it can actually be verified.
    """
    if request.client and request.client.host:
        return request.client.host
    return "unknown"

