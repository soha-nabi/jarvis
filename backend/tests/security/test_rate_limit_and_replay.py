import hashlib

from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from starlette.requests import Request

from app.core.config import Settings
from app.core.rate_limit import client_ip_key
from app.main import create_app


def _make_request(
    headers: dict[str, str],
    client: tuple[str, int] | None = ("10.0.0.5", 50000),
) -> Request:
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/webhooks/kipps/verify",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": client,
        "query_string": b"",
        "http_version": "1.1",
        "scheme": "http",
        "server": ("testserver", 80),
        "root_path": "",
    }
    return Request(scope)


def test_client_ip_key_ignores_forwarded_for_header() -> None:
    request = _make_request({"X-Forwarded-For": "1.1.1.1, 2.2.2.2"})
    assert client_ip_key(request) == "10.0.0.5"


def test_client_ip_key_falls_back_when_scope_has_no_client() -> None:
    assert client_ip_key(_make_request({}, client=None)) == "unknown"


async def test_rate_limit_is_not_bypassed_by_rotating_forwarded_for() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        kipps_webhook_secret=SecretStr("kipps-secret"),
        rate_limit_requests_per_minute=2,
    )
    app = create_app(settings)

    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            statuses = []
            for idx, spoofed_ip in enumerate(["1.1.1.1", "2.2.2.2", "3.3.3.3"]):
                response = await client.post(
                    "/api/v1/webhooks/kipps/verify",
                    headers={"x-kipps-secret": "kipps-secret", "X-Forwarded-For": spoofed_ip},
                    content=f'{{"event":"evt-{idx}"}}'.encode(),
                )
                statuses.append(response.status_code)

    assert statuses == [200, 200, 429]


async def test_replayed_body_is_rejected_without_idempotency_header() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        kipps_webhook_secret=SecretStr("kipps-secret"),
    )
    app = create_app(settings)
    body = b'{"event":"message.received","id":"wamid.abc123"}'

    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            first = await client.post(
                "/api/v1/webhooks/kipps/verify",
                headers={"x-kipps-secret": "kipps-secret"},
                content=body,
            )
            replay = await client.post(
                "/api/v1/webhooks/kipps/verify",
                headers={"x-kipps-secret": "kipps-secret"},
                content=body,
            )

    assert first.status_code == 200
    assert first.json()["idempotency_key"] == hashlib.sha256(body).hexdigest()
    assert replay.status_code == 409
    assert replay.json()["error"]["code"] == "duplicate_request"


async def test_distinct_bodies_without_idempotency_header_are_both_accepted() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        kipps_webhook_secret=SecretStr("kipps-secret"),
    )
    app = create_app(settings)

    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            first = await client.post(
                "/api/v1/webhooks/kipps/verify",
                headers={"x-kipps-secret": "kipps-secret"},
                content=b'{"event":"message.received","id":"wamid.abc123"}',
            )
            second = await client.post(
                "/api/v1/webhooks/kipps/verify",
                headers={"x-kipps-secret": "kipps-secret"},
                content=b'{"event":"message.received","id":"wamid.def456"}',
            )

    assert first.status_code == 200
    assert second.status_code == 200


async def test_explicit_idempotency_header_takes_precedence_over_body_hash() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        n8n_webhook_secret=SecretStr("n8n-secret"),
    )
    app = create_app(settings)

    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            first = await client.post(
                "/api/v1/webhooks/n8n/verify",
                headers={"x-n8n-secret": "n8n-secret", "X-Idempotency-Key": "evt-001"},
                content=b'{"event":"first"}',
            )
            # A different body under the same explicit key is still a duplicate.
            second = await client.post(
                "/api/v1/webhooks/n8n/verify",
                headers={"x-n8n-secret": "n8n-secret", "X-Idempotency-Key": "evt-001"},
                content=b'{"event":"second"}',
            )

    assert first.status_code == 200
    assert first.json()["idempotency_key"] == "evt-001"
    assert second.status_code == 409
