import json
import logging
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from app.observability.redaction import redact_string, redact_value

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")
correlation_id_ctx: ContextVar[str] = ContextVar("correlation_id", default="-")

_STANDARD_RECORD_ATTRS = frozenset(
    {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "taskName",
    }
)


class StructuredJsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON with redaction and correlation IDs."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_string(record.getMessage()),
            "request_id": request_id_ctx.get(),
            "correlation_id": correlation_id_ctx.get(),
        }

        for key, val in record.__dict__.items():
            if key not in _STANDARD_RECORD_ATTRS and not key.startswith("_"):
                payload[key] = redact_value(val, key)

        if record.exc_info:
            payload["exception"] = redact_string(self.formatException(record.exc_info))

        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger with structured JSON output."""
    root = logging.getLogger()
    root.setLevel(level.upper())

    handler = logging.StreamHandler()
    handler.setFormatter(StructuredJsonFormatter())

    root.handlers.clear()
    root.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """Return a named logger."""
    return logging.getLogger(name)


class IntegrationLogger:
    """Structured logger helper for external integration adapters."""

    def __init__(self, provider: str) -> None:
        self._provider = provider
        self._logger = get_logger(f"app.integrations.{provider}")

    def log_call(
        self,
        action: str,
        *,
        status: str,
        duration_ms: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self._logger.info(
            "integration_call",
            extra={
                "provider": self._provider,
                "action": action,
                "status": status,
                "duration_ms": round(duration_ms, 2) if duration_ms is not None else None,
                "metadata": redact_value(metadata or {}),
            },
        )
