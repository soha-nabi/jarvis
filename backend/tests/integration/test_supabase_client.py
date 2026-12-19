import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.exceptions import ExternalServiceError
from app.integrations.supabase_client import SupabaseClient


async def test_supabase_client_retries_and_raises_on_transport_error() -> None:
    attempts = 0

    def failing_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ConnectTimeout("timed out")

    settings = Settings(
        _env_file=None,
        supabase_url="https://test.supabase.co",
        supabase_anon_key=SecretStr("sb_publishable_test"),
        supabase_max_retries=2,
    )
    client = SupabaseClient(
        settings,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(failing_handler)),
    )

    with pytest.raises(ExternalServiceError) as exc_info:
        await client.request("GET", "/rest/v1/personal_commitments")

    assert attempts == 3
    assert "Database connection failed after retries" in exc_info.value.message


async def test_supabase_client_check_connection_handles_unconfigured_and_ok() -> None:
    unconf = SupabaseClient(Settings(_env_file=None))
    ok, msg = await unconf.check_connection()
    assert ok is False
    assert "Missing credentials" in msg
    await unconf.close()

    def ok_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/auth/v1/settings"
        return httpx.Response(200, json={"external": {"email": True}})

    settings = Settings(
        _env_file=None,
        supabase_url="https://test.supabase.co",
        supabase_anon_key=SecretStr("sb_publishable_test"),
    )
    conf = SupabaseClient(
        settings,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(ok_handler)),
    )
    ok_live, msg_live = await conf.check_connection()
    assert ok_live is True
    assert "Connected" in msg_live
