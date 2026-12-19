from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.exceptions import (
    BadRequestError,
    ExternalServiceError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
    register_exception_handlers,
)
from app.middleware.correlation import CorrelationMiddleware


async def test_standardized_error_responses() -> None:
    test_app = FastAPI()
    test_app.add_middleware(CorrelationMiddleware)
    register_exception_handlers(test_app)

    @test_app.get("/bad")
    async def bad() -> None:
        raise BadRequestError("Invalid payload", details={"field": "title"})

    @test_app.get("/unauth")
    async def unauth() -> None:
        raise UnauthorizedError()

    @test_app.get("/forbid")
    async def forbid() -> None:
        raise ForbiddenError()

    @test_app.get("/missing")
    async def missing() -> None:
        raise NotFoundError()

    @test_app.get("/ext")
    async def ext() -> None:
        raise ExternalServiceError("Kipps", "Timeout")

    @test_app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("sensitive_secret=sk-1234567890abcdef1234")

    @test_app.get("/validate/{item_id}")
    async def validate(item_id: int) -> dict[str, int]:
        return {"item_id": item_id}

    transport = ASGITransport(app=test_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r_bad = await client.get("/bad", headers={"X-Correlation-ID": "corr-123"})
        assert r_bad.status_code == 400
        assert r_bad.json()["error"]["code"] == "bad_request"
        assert r_bad.json()["error"]["correlation_id"] == "corr-123"

        assert (await client.get("/unauth")).status_code == 401
        assert (await client.get("/forbid")).status_code == 403
        assert (await client.get("/missing")).status_code == 404
        assert (await client.get("/ext")).status_code == 502

        r_val = await client.get("/validate/not-an-int")
        assert r_val.status_code == 422
        assert r_val.json()["error"]["code"] == "validation_error"

        r_boom = await client.get("/boom")
        assert r_boom.status_code == 500
        assert r_boom.json()["error"]["code"] == "internal_server_error"
        assert "sk-1234567890" not in r_boom.text

        r_http = await client.get("/does-not-exist")
        assert r_http.status_code == 404
        assert r_http.json()["error"]["code"] == "http_404"


def test_settings_used_by_exception_test_sanity() -> None:
    assert Settings(_env_file=None).environment == "development"
