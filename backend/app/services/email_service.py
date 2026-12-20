from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from email.utils import parseaddr
from typing import TypeVar
from uuid import UUID

from app.core.exceptions import AppError, BadRequestError, ForbiddenError, UnauthorizedError
from app.core.security import AuthenticatedUser
from app.core.webhook_security import DuplicateWebhookError, ReplayStore
from app.integrations.gemini_client import GeminiClient
from app.integrations.gmail_client import (
    GmailClient,
    GmailInsufficientScopeError,
    GmailRateLimitError,
)
from app.integrations.google_calendar import GoogleTokenExpiredError
from app.repositories.email import EmailRepository
from app.schemas.email import (
    ApprovalRequestRecord,
    EmailApprovalDecisionRequest,
    EmailDraftCreateRequest,
    EmailDraftRecord,
    EmailLabel,
    EmailMessageDetail,
    EmailMessageSummary,
    EmailModifyLabelsRequest,
    EmailReplyDraftRequest,
    EmailSendRequest,
    EmailSendResponse,
    EmailSummaryResponse,
    EmailThreadResponse,
)
from app.services.google_oauth_service import GoogleOAuthService
from app.services.memory_service import MemoryContextProvider

T = TypeVar("T")
SEND_IDEMPOTENCY_TTL_SECONDS = 3600


class EmailService:
    """Autonomous Email Management Engine with strict user-approval enforcement."""

    def __init__(
        self,
        email_repo: EmailRepository,
        oauth_service: GoogleOAuthService,
        gmail_client: GmailClient,
        gemini_client: GeminiClient,
        replay_store: ReplayStore,
        memory_provider: MemoryContextProvider | None = None,
    ) -> None:
        self._repo = email_repo
        self._oauth = oauth_service
        self._gmail = gmail_client
        self._gemini = gemini_client
        self._replay_store = replay_store
        self._memory = memory_provider

    async def _with_gmail_token(
        self,
        owner_id: UUID,
        fn: Callable[[str], Awaitable[T]],
    ) -> T:
        token = await self._oauth.get_valid_access_token(owner_id)
        if not token:
            raise UnauthorizedError("Google account is not connected. Connect Google first.")

        try:
            return await fn(token)
        except GoogleTokenExpiredError as exc:
            refreshed = await self._oauth.get_valid_access_token(owner_id, force_refresh=True)
            if not refreshed:
                raise UnauthorizedError(
                    "Google authorization expired. Please reconnect Google."
                ) from exc
            try:
                return await fn(refreshed)
            except GmailInsufficientScopeError as exc:
                raise ForbiddenError(str(exc)) from exc
            except GmailRateLimitError as exc:
                raise AppError(str(exc), status_code=429, code="rate_limited") from exc
        except GmailInsufficientScopeError as exc:
            raise ForbiddenError(str(exc)) from exc
        except GmailRateLimitError as exc:
            raise AppError(str(exc), status_code=429, code="rate_limited") from exc

    async def list_messages(
        self,
        user: AuthenticatedUser,
        *,
        q: str | None = None,
        unread_only: bool = False,
        label_ids: list[str] | None = None,
        max_results: int = 20,
    ) -> list[EmailMessageSummary]:
        effective_labels = list(label_ids or [])
        if unread_only and "UNREAD" not in effective_labels:
            effective_labels.append("UNREAD")
        return await self._with_gmail_token(
            user.user_id,
            lambda token: self._gmail.list_messages(
                token, q=q, label_ids=effective_labels or None, max_results=max_results
            ),
        )

    async def get_message(self, user: AuthenticatedUser, message_id: str) -> EmailMessageDetail:
        return await self._with_gmail_token(
            user.user_id,
            lambda token: self._gmail.get_message(token, message_id),
        )

    async def get_thread(self, user: AuthenticatedUser, thread_id: str) -> EmailThreadResponse:
        return await self._with_gmail_token(
            user.user_id,
            lambda token: self._gmail.get_thread(token, thread_id),
        )

    async def list_labels(self, user: AuthenticatedUser) -> list[EmailLabel]:
        return await self._with_gmail_token(
            user.user_id,
            lambda token: self._gmail.list_labels(token),
        )

    async def modify_labels(
        self,
        user: AuthenticatedUser,
        message_id: str,
        data: EmailModifyLabelsRequest,
    ) -> EmailMessageSummary:
        return await self._with_gmail_token(
            user.user_id,
            lambda token: self._gmail.modify_message_labels(
                token,
                message_id,
                add_labels=data.add_label_ids,
                remove_labels=data.remove_label_ids,
            ),
        )

    async def mark_as_read(self, user: AuthenticatedUser, message_id: str) -> EmailMessageSummary:
        return await self.modify_labels(
            user,
            message_id,
            EmailModifyLabelsRequest(remove_label_ids=["UNREAD"]),
        )

    async def summarize_message(
        self,
        user: AuthenticatedUser,
        message_id: str,
    ) -> EmailSummaryResponse:
        detail = await self.get_message(user, message_id)
        result = await self._gemini.summarize_email(
            sender=detail.sender,
            subject=detail.subject,
            body_text=detail.body_text or detail.snippet,
        )
        urgency = str(result.get("urgency") or "normal").lower()
        if urgency not in ("low", "normal", "high"):
            urgency = "normal"
        raw_items = result.get("action_items") or []
        action_items = [str(item) for item in raw_items] if isinstance(raw_items, list) else []
        return EmailSummaryResponse(
            message_id=message_id,
            summary=str(result.get("summary") or detail.snippet),
            action_items=action_items,
            urgency=urgency,  # type: ignore[arg-type]
            untrusted_content_treated_as_data=True,
        )

    async def list_drafts(
        self, user: AuthenticatedUser, user_jwt: str
    ) -> list[EmailDraftRecord]:
        return await self._repo.list_drafts_for_user(user, user_jwt)

    async def create_draft(
        self,
        data: EmailDraftCreateRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> EmailDraftRecord:
        approval = await self._repo.create_approval_for_user(
            {
                "action_type": "send_email",
                "title": f"Send email: {data.subject}",
                "summary": f"To {data.to_email}",
                "payload": {
                    "to": data.to_email,
                    "subject": data.subject,
                    "body": data.body,
                    "thread_id": data.thread_id,
                },
                "status": "pending",
            },
            user,
            user_jwt,
        )

        external_draft_id: str | None = None
        token = await self._oauth.get_valid_access_token(user.user_id)
        if token:
            try:
                external_draft_id = await self._gmail.create_draft(
                    token,
                    to_email=data.to_email,
                    subject=data.subject,
                    body=data.body,
                    thread_id=data.thread_id,
                )
            except Exception:
                # Keep local draft awaiting approval even if Gmail draft sync is unavailable
                external_draft_id = None

        return await self._repo.create_draft_for_user(
            {
                "external_draft_id": external_draft_id,
                "to_email": data.to_email,
                "subject": data.subject,
                "body": data.body,
                "status": "awaiting_approval",
                "approval_id": str(approval.id),
            },
            user,
            user_jwt,
        )

    async def generate_reply_draft(
        self,
        message_id: str,
        data: EmailReplyDraftRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> EmailDraftRecord:
        detail = await self.get_message(user, message_id)
        _, recipient_email = parseaddr(detail.sender)
        if not recipient_email:
            raise BadRequestError("Original message does not contain a valid sender email address")

        ai_reply = await self._gemini.draft_reply(
            sender=detail.sender,
            subject=detail.subject,
            body_text=detail.body_text or detail.snippet,
            instructions=data.instructions,
            tone=data.tone,
        )
        default_subject = (
            detail.subject if detail.subject.lower().startswith("re:") else f"Re: {detail.subject}"
        )
        draft_subject = str(ai_reply.get("subject") or default_subject).strip() or default_subject
        draft_body = str(ai_reply.get("body") or "").strip()
        if not draft_body:
            raise BadRequestError("AI did not produce a reply body")

        return await self.create_draft(
            EmailDraftCreateRequest(
                to_email=recipient_email,
                subject=draft_subject,
                body=draft_body,
                thread_id=detail.thread_id,
            ),
            user,
            user_jwt,
        )

    async def decide_draft_approval(
        self,
        draft_id: UUID,
        data: EmailApprovalDecisionRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> ApprovalRequestRecord:
        draft = await self._repo.get_draft_by_id_for_user(draft_id, user, user_jwt)
        if draft.status == "sent":
            raise DuplicateWebhookError("Email draft has already been sent")
        if draft.approval_id is None:
            raise ForbiddenError("Draft has no associated approval request")

        now = datetime.now(UTC).isoformat()
        new_status = "approved" if data.decision == "approve" else "rejected"
        approval = await self._repo.update_approval_for_user(
            draft.approval_id,
            {"status": new_status, "decided_at": now},
            user,
            user_jwt,
        )
        if data.decision == "reject":
            await self._repo.update_draft_for_user(
                draft.id,
                {"status": "discarded"},
                user,
                user_jwt,
            )
        return approval

    async def send_approved_draft(
        self,
        draft_id: UUID,
        data: EmailSendRequest | None,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> EmailSendResponse:
        draft = await self._repo.get_draft_by_id_for_user(draft_id, user, user_jwt)
        if draft.status == "sent" or draft.external_message_id:
            raise DuplicateWebhookError("Email draft has already been sent")

        if draft.approval_id is None:
            raise ForbiddenError("Explicit user approval is required before sending email")

        approval = await self._repo.get_approval_by_id_for_user(
            draft.approval_id, user, user_jwt
        )
        if approval.action_type != "send_email":
            raise ForbiddenError("Invalid approval action type for email send")
        if approval.status == "executed":
            raise DuplicateWebhookError("Email send approval has already been executed")
        if approval.status != "approved":
            raise ForbiddenError("Email draft must be explicitly approved before sending")

        idem_suffix = (
            data.idempotency_key.strip() if data and data.idempotency_key else str(draft_id)
        )
        idem_key = f"email_send:{user.user_id}:{draft_id}:{idem_suffix}"
        if self._replay_store.seen_or_record(idem_key, SEND_IDEMPOTENCY_TTL_SECONDS):
            raise DuplicateWebhookError("Duplicate email send request")

        thread_id = (
            str(approval.payload.get("thread_id"))
            if isinstance(approval.payload, dict) and approval.payload.get("thread_id")
            else None
        )
        external_message_id = await self._with_gmail_token(
            user.user_id,
            lambda token: self._gmail.send_message(
                token,
                to_email=draft.to_email,
                subject=draft.subject,
                body=draft.body,
                thread_id=thread_id,
            ),
        )

        now = datetime.now(UTC).isoformat()
        updated_draft = await self._repo.update_draft_for_user(
            draft.id,
            {"status": "sent", "external_message_id": external_message_id},
            user,
            user_jwt,
        )
        await self._repo.update_approval_for_user(
            approval.id,
            {
                "status": "executed",
                "executed_at": now,
                "result": {"external_message_id": external_message_id},
            },
            user,
            user_jwt,
        )
        return EmailSendResponse(
            ok=True,
            draft=updated_draft,
            external_message_id=external_message_id,
        )
