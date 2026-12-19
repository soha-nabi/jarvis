import json
import logging

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.middleware.correlation import CorrelationMiddleware
from app.observability.logger import StructuredJsonFormatter


async def test_correlation_middleware_sets_headers_and_logs(caplog: object) -> None:
    test_app = FastAPI()
    test_app.add_middleware(CorrelationMiddleware)

    @test_app.get("/ping")
    async def ping() -> dict[str, str]:
        return {"ok": "true"}

    logger = logging.getLogger("app.http")
    records: list[logging.LogRecord] = []

    class CaptureHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    handler = CaptureHandler()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

    try:
        transport = ASGITransport(app=test_app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.get("/ping", headers={"X-Correlation-ID": "trace-xyz"})
            assert res.status_code == 200
            assert res.headers["X-Correlation-ID"] == "trace-xyz"
            assert res.headers["X-Request-ID"]

            res_auto = await client.get("/ping")
            assert res_auto.headers["X-Correlation-ID"] == res_auto.headers["X-Request-ID"]
    finally:
        logger.removeHandler(handler)

    assert len(records) == 2
    formatted = json.loads(StructuredJsonFormatter().format(records[0]))
    assert formatted["message"] == "http_request_completed"
    assert formatted["status_code"] == 200
    assert formatted["duration_ms"] >= 0
