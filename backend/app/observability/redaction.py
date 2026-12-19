import re
from typing import Any

SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "authorization",
        "api_key",
        "apikey",
        "access_token",
        "refresh_token",
        "token",
        "secret",
        "password",
        "service_role_key",
        "supabase_service_role_key",
        "supabase_anon_key",
        "kipps_api_key",
        "kipps_webhook_secret",
        "gemini_api_key",
        "tavily_api_key",
        "linkup_api_key",
        "google_client_secret",
        "token_encryption_key",
        "x-kipps-secret",
        "x-cron-secret",
        "cookie",
        "set-cookie",
    }
)

REDACTED = "[REDACTED]"

_TOKEN_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE),
    re.compile(r"(Api-Key\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE),
    re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b"),
    re.compile(r"\bsb_(?:publishable|secret)_[A-Za-z0-9_-]+\b"),
    re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
)


def redact_string(value: str) -> str:
    """Mask common token and credential patterns inside a string."""
    result = value
    for pattern in _TOKEN_PATTERNS:
        if pattern.groups:
            result = pattern.sub(rf"\1{REDACTED}", result)
        else:
            result = pattern.sub(REDACTED, result)
    return result


def redact_value(value: Any, key_hint: str | None = None) -> Any:
    """Recursively redact sensitive keys and token patterns."""
    if key_hint and key_hint.lower() in SENSITIVE_KEYS:
        return REDACTED
    if isinstance(value, dict):
        return {k: redact_value(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_value(item) for item in value)
    if isinstance(value, str):
        return redact_string(value)
    return value
