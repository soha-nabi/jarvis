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
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
