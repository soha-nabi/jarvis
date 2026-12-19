import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.observability.logger import correlation_id_ctx, get_logger, request_id_ctx

logger = get_logger("app.http")


class CorrelationMiddleware(BaseHTTPMiddleware):
    """Assigns request/correlation IDs, tracks duration, and emits structured access logs."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        req_id = str(uuid.uuid4())
        corr_id = request.headers.get("X-Correlation-ID") or req_id

        req_token = request_id_ctx.set(req_id)
        corr_token = correlation_id_ctx.set(corr_id)
        started = time.perf_counter()

        try:
            response = await call_next(request)
        except Exception:
            duration_ms = (time.perf_counter() - started) * 1000
            logger.exception(
                "http_request_failed",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "duration_ms": round(duration_ms, 2),
                },
            )
            request_id_ctx.reset(req_token)
            correlation_id_ctx.reset(corr_token)
            raise

        duration_ms = (time.perf_counter() - started) * 1000
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Correlation-ID"] = corr_id

        logger.info(
            "http_request_completed",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": round(duration_ms, 2),
            },
        )

        request_id_ctx.reset(req_token)
        correlation_id_ctx.reset(corr_token)
        return response
