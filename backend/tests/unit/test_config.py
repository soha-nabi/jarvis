import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings, get_settings


def test_settings_defaults() -> None:
    settings = Settings(_env_file=None)
    assert settings.app_name == "JARVIS Backend"
    assert settings.environment == "development"
    assert settings.cors_origins == ["http://localhost:5173"]
    assert settings.has_secret(settings.kipps_api_key) is False


def test_settings_parses_comma_and_json_cors_origins() -> None:
    csv_settings = Settings(_env_file=None, cors_origins="http://localhost:5173, https://jarvis.app")
    assert csv_settings.cors_origins == ["http://localhost:5173", "https://jarvis.app"]

    json_settings = Settings(_env_file=None, cors_origins='["http://localhost:3000"]')
    assert json_settings.cors_origins == ["http://localhost:3000"]


def test_settings_rejects_invalid_url_scheme() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, supabase_url="ftp://invalid.example.com")


def test_has_secret_checks_non_empty() -> None:
    settings = Settings(_env_file=None, kipps_api_key=SecretStr("kipps_test_key"))
    assert settings.has_secret(settings.kipps_api_key) is True


def test_get_settings_returns_cached_instance() -> None:
    get_settings.cache_clear()
    first = get_settings()
    second = get_settings()
    assert first is second
