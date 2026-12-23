from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "JARVIS Backend"
    app_version: str = "0.1.0"
    environment: Literal["development", "staging", "production", "test"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    # Any localhost/127.0.0.1 port is allowed by default so `vite` on 5174 (port
    # already taken) still reaches the API. Set to "" to disable in production.
    cors_origin_regex: str = r"^http://(localhost|127\.0\.0\.1)(:\d+)?$"

    # Supabase (server-side only; never expose service role key to frontend)
    supabase_url: str = ""
    supabase_anon_key: SecretStr = SecretStr("")
    supabase_service_role_key: SecretStr = SecretStr("")
    supabase_jwt_secret: SecretStr = SecretStr("")
    supabase_jwt_audience: str = "authenticated"
    supabase_jwt_algorithms: list[str] = Field(default_factory=lambda: ["ES256", "RS256", "HS256"])
    supabase_jwks_cache_ttl_seconds: int = 3600
    supabase_timeout_seconds: float = 10.0
    supabase_max_retries: int = 2

    # Automation & Messaging
    n8n_webhook_url: str = ""
    n8n_api_key: SecretStr = SecretStr("")
    n8n_webhook_secret: SecretStr = SecretStr("")
    kipps_api_key: SecretStr = SecretStr("")
    kipps_workflow_webhook_url: str = ""
    kipps_voice_webhook_url: str = ""
    kipps_webhook_secret: SecretStr = SecretStr("")
    # Shared secret the n8n "Master Action Engine" sends as X-Jarvis-Key.
    # Falls back to n8n_webhook_secret when unset.
    jarvis_action_key: SecretStr = SecretStr("")

    # Security & Rate Limiting
    webhook_replay_window_seconds: int = 300
    rate_limit_requests_per_minute: int = 120

    # AI & Web Search
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-2.0-flash"
    gemini_api_base_url: str = "https://generativelanguage.googleapis.com/v1beta/models"
    tavily_api_key: SecretStr = SecretStr("")
    linkup_api_key: SecretStr = SecretStr("")
    # Overridable so a proxy (or the local end-to-end harness) can sit in front of them.
    tavily_search_url: str = "https://api.tavily.com/search"
    linkup_search_url: str = "https://api.linkup.so/v1/search"

    # Google OAuth & Calendar
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")
    google_redirect_uri: str = ""
    token_encryption_key: SecretStr = SecretStr("")
    oauth_state_secret: SecretStr = SecretStr("")
    app_url: str = "http://localhost:5173"
    default_timezone: str = "Asia/Kolkata"

    @field_validator("cors_origins", "supabase_jwt_algorithms", mode="before")
    @classmethod
    def parse_string_list(cls, value: object) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                import json

                parsed = json.loads(stripped)
                return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in stripped.split(",") if item.strip()]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        raise ValueError("must be a list or comma-separated string")

    @field_validator("supabase_url", "n8n_webhook_url", "kipps_workflow_webhook_url", "app_url")
    @classmethod
    def validate_optional_http_url(cls, value: str) -> str:
        cleaned = value.strip().rstrip("/")
        if cleaned and not (cleaned.startswith("https://") or cleaned.startswith("http://")):
            raise ValueError("URL must start with http:// or https://")
        return cleaned

    @property
    def supabase_issuer(self) -> str:
        if not self.supabase_url:
            return ""
        return f"{self.supabase_url}/auth/v1"

    @property
    def supabase_jwks_url(self) -> str:
        if not self.supabase_url:
            return ""
        return f"{self.supabase_url}/auth/v1/.well-known/jwks.json"

    def has_secret(self, secret: SecretStr) -> bool:
        return bool(secret.get_secret_value().strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
