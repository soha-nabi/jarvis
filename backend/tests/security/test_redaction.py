import json
import logging

from app.observability.logger import IntegrationLogger, StructuredJsonFormatter
from app.observability.redaction import REDACTED, redact_string, redact_value


def test_redact_string_masks_tokens_and_keys() -> None:
    sample = (
        "Authorization: Bearer super_secret_token_123 "
        "Api-Key kipps_live_abc123 "
        "jwt=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.sig123 "
        "sb=sb_secret_abcDEF123456 "
        "gemini=AIzaSyA1234567890123456789012345 "
        "openai=sk-proj-1234567890abcdef1234"
    )
    redacted = redact_string(sample)
    assert "super_secret_token_123" not in redacted
    assert "kipps_live_abc123" not in redacted
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
    assert "sb_secret_abcDEF123456" not in redacted
    assert "AIzaSyA1234567890" not in redacted
    assert "sk-proj-1234567890" not in redacted
    assert REDACTED in redacted


def test_redact_value_masks_sensitive_keys_recursively() -> None:
    payload = {
        "user_id": "u-1",
        "authorization": "Bearer xyz",
        "nested": {"kipps_api_key": "secret-val", "safe": "ok"},
    }
    cleaned = redact_value(payload)
    assert cleaned["user_id"] == "u-1"
    assert cleaned["authorization"] == REDACTED
    assert cleaned["nested"]["kipps_api_key"] == REDACTED
    assert cleaned["nested"]["safe"] == "ok"


def test_structured_formatter_redacts_logs_and_integration_logger() -> None:
    records: list[logging.LogRecord] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    target = logging.getLogger("app.integrations.kipps")
    handler = Capture()
    target.addHandler(handler)
    target.setLevel(logging.INFO)
    try:
        IntegrationLogger("kipps").log_call(
            "sync_contact",
            status="ok",
            duration_ms=12.345,
            metadata={"api_key": "kipps_secret_999", "stage": "active"},
        )
    finally:
        target.removeHandler(handler)

    line = StructuredJsonFormatter().format(records[0])
    parsed = json.loads(line)
    assert "kipps_secret_999" not in line
    assert parsed["metadata"]["api_key"] == REDACTED
    assert parsed["metadata"]["stage"] == "active"
