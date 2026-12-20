import base64
from email.message import EmailMessage
from typing import Any

import httpx

from app.core.exceptions import ExternalServiceError
from app.integrations.google_calendar import GoogleTokenExpiredError
from app.observability.logger import IntegrationLogger
from app.schemas.email import (
    EmailLabel,
    EmailMessageDetail,
    EmailMessageSummary,
    EmailThreadResponse,
)

GMAIL_BASE_URL = "https://gmail.googleapis.com/gmail/v1/users/me"


class GmailInsufficientScopeError(Exception):
    """Raised when Google returns 403 due to missing Gmail OAuth scopes."""


class GmailRateLimitError(Exception):
    """Raised when Gmail API returns HTTP 429 rate limit exceeded."""


def _decode_b64url(data: str) -> str:
    padded = data + "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="replace")


def _encode_rfc2822_message(to_email: str, subject: str, body: str) -> str:
    msg = EmailMessage()
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body, subtype="plain", charset="utf-8")
    return base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii").rstrip("=")


def _extract_headers(payload: dict[str, Any]) -> dict[str, str]:
    headers: dict[str, str] = {}
    for header in payload.get("headers") or []:
        name = str(header.get("name") or "").lower()
        value = str(header.get("value") or "")
        if name:
            headers[name] = value
    return headers


def _extract_body_text(payload: dict[str, Any]) -> str:
    mime_type = str(payload.get("mimeType") or "")
    body_data = (payload.get("body") or {}).get("data")
    if mime_type == "text/plain" and isinstance(body_data, str) and body_data:
        return _decode_b64url(body_data)

    for part in payload.get("parts") or []:
        text = _extract_body_text(part)
        if text:
            return text

    if isinstance(body_data, str) and body_data:
        return _decode_b64url(body_data)
    return ""


def _parse_message_detail(raw: dict[str, Any]) -> EmailMessageDetail:
    payload = raw.get("payload") or {}
    headers = _extract_headers(payload)
    label_ids = [str(lbl) for lbl in (raw.get("labelIds") or [])]
    return EmailMessageDetail(
        id=str(raw["id"]),
        thread_id=raw.get("threadId"),
        subject=headers.get("subject") or "(No subject)",
        sender=headers.get("from") or "",
        to=headers.get("to") or "",
        snippet=str(raw.get("snippet") or ""),
        date=headers.get("date"),
        label_ids=label_ids,
        is_unread="UNREAD" in label_ids,
        body_text=_extract_body_text(payload),
    )


class GmailClient:
    """Async Gmail REST v1 client."""

    def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=httpx.Timeout(10.0))
        self._log = IntegrationLogger("gmail")

    async def _request(
        self,
        method: str,
        path: str,
        access_token: str,
        *,
        params: list[tuple[str, str | int | float | bool | None]] | dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> httpx.Response:
        url = f"{GMAIL_BASE_URL}{path}"
        try:
            resp = await self._client.request(
                method,
                url,
                headers={"Authorization": f"Bearer {access_token}"},
                params=params,
                json=json_body,
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise ExternalServiceError(
                "Gmail", f"Request failed: {type(exc).__name__}"
            ) from exc

        self._log.log_call(f"{method} {path}", status=str(resp.status_code))
        if resp.status_code == 401:
            raise GoogleTokenExpiredError("Google access token expired")
        if resp.status_code == 403:
            raise GmailInsufficientScopeError(
                "Insufficient Gmail permissions. Reconnect Google with Gmail scopes."
            )
        if resp.status_code == 429:
            raise GmailRateLimitError("Gmail API rate limit exceeded. Please retry shortly.")
        return resp

    async def list_messages(
        self,
        access_token: str,
        *,
        q: str | None = None,
        label_ids: list[str] | None = None,
        max_results: int = 20,
    ) -> list[EmailMessageSummary]:
        params: list[tuple[str, str | int | float | bool | None]] = [("maxResults", max_results)]
        if q:
            params.append(("q", q))
        for lbl in label_ids or []:
            params.append(("labelIds", lbl))

        resp = await self._request("GET", "/messages", access_token, params=params)
        if resp.status_code != 200:
            raise ExternalServiceError("Gmail", f"Failed to list messages ({resp.status_code})")

        refs = resp.json().get("messages") or []
        summaries: list[EmailMessageSummary] = []
        for ref in refs:
            msg_id = ref.get("id")
            if not msg_id:
                continue
            detail = await self.get_message(access_token, str(msg_id), metadata_only=True)
            summaries.append(EmailMessageSummary(**detail.model_dump(exclude={"body_text"})))
        return summaries

    async def get_message(
        self,
        access_token: str,
        message_id: str,
        *,
        metadata_only: bool = False,
    ) -> EmailMessageDetail:
        fmt = "metadata" if metadata_only else "full"
        resp = await self._request(
            "GET",
            f"/messages/{message_id}",
            access_token,
            params={"format": fmt},
        )
        if resp.status_code != 200:
            raise ExternalServiceError("Gmail", f"Failed to fetch message ({resp.status_code})")
        return _parse_message_detail(resp.json())

    async def get_thread(self, access_token: str, thread_id: str) -> EmailThreadResponse:
        resp = await self._request(
            "GET",
            f"/threads/{thread_id}",
            access_token,
            params={"format": "full"},
        )
        if resp.status_code != 200:
            raise ExternalServiceError("Gmail", f"Failed to fetch thread ({resp.status_code})")
        data = resp.json()
        messages = [_parse_message_detail(m) for m in (data.get("messages") or [])]
        return EmailThreadResponse(thread_id=str(data.get("id") or thread_id), messages=messages)

    async def list_labels(self, access_token: str) -> list[EmailLabel]:
        resp = await self._request("GET", "/labels", access_token)
        if resp.status_code != 200:
            raise ExternalServiceError("Gmail", f"Failed to list labels ({resp.status_code})")
        labels = resp.json().get("labels") or []
        return [
            EmailLabel(
                id=str(lbl["id"]),
                name=str(lbl.get("name") or lbl["id"]),
                type=lbl.get("type"),
            )
            for lbl in labels
            if lbl.get("id")
        ]

    async def modify_message_labels(
        self,
        access_token: str,
        message_id: str,
        *,
        add_labels: list[str] | None = None,
        remove_labels: list[str] | None = None,
    ) -> EmailMessageSummary:
        resp = await self._request(
            "POST",
            f"/messages/{message_id}/modify",
            access_token,
            json_body={
                "addLabelIds": add_labels or [],
                "removeLabelIds": remove_labels or [],
            },
        )
        if resp.status_code != 200:
            raise ExternalServiceError("Gmail", f"Failed to modify labels ({resp.status_code})")
        detail = _parse_message_detail(resp.json())
        return EmailMessageSummary(**detail.model_dump(exclude={"body_text"}))

    async def create_draft(
        self,
        access_token: str,
        *,
        to_email: str,
        subject: str,
        body: str,
        thread_id: str | None = None,
    ) -> str | None:
        message_obj: dict[str, Any] = {
            "raw": _encode_rfc2822_message(to_email, subject, body),
        }
        if thread_id:
            message_obj["threadId"] = thread_id

        resp = await self._request(
            "POST",
            "/drafts",
            access_token,
            json_body={"message": message_obj},
        )
        if resp.status_code not in (200, 201):
            raise ExternalServiceError("Gmail", f"Failed to create draft ({resp.status_code})")
        draft_id = resp.json().get("id")
        return str(draft_id) if draft_id else None

    async def send_message(
        self,
        access_token: str,
        *,
        to_email: str,
        subject: str,
        body: str,
        thread_id: str | None = None,
    ) -> str:
        message_obj: dict[str, Any] = {
            "raw": _encode_rfc2822_message(to_email, subject, body),
        }
        if thread_id:
            message_obj["threadId"] = thread_id

        resp = await self._request(
            "POST",
            "/messages/send",
            access_token,
            json_body=message_obj,
        )
        if resp.status_code not in (200, 201):
            raise ExternalServiceError("Gmail", f"Failed to send email ({resp.status_code})")
        msg_id = resp.json().get("id")
        if not msg_id:
            raise ExternalServiceError("Gmail", "Send response missing message id")
        return str(msg_id)

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()
