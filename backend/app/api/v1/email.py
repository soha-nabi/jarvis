from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, status

from app.core.dependencies import get_email_service
from app.core.security import AuthenticatedUser, get_current_user, get_raw_bearer_token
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
from app.services.email_service import EmailService

email_router = APIRouter(prefix="/email", tags=["Email"])


@email_router.get("/messages", response_model=list[EmailMessageSummary])
async def list_messages(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[EmailService, Depends(get_email_service)],
    q: str | None = None,
    unread_only: bool = False,
    label_ids: Annotated[list[str] | None, Query()] = None,
    max_results: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[EmailMessageSummary]:
    """List or search Gmail messages for the authenticated user."""
    return await service.list_messages(
        current_user,
        q=q,
        unread_only=unread_only,
        label_ids=label_ids,
        max_results=max_results,
    )


@email_router.get("/messages/{message_id}", response_model=EmailMessageDetail)
async def get_message(
    message_id: str,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[EmailService, Depends(get_email_service)],
) -> EmailMessageDetail:
    """Retrieve a single Gmail message."""
    return await service.get_message(current_user, message_id)


@email_router.get("/threads/{thread_id}", response_model=EmailThreadResponse)
async def get_thread(
    thread_id: str,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[EmailService, Depends(get_email_service)],
) -> EmailThreadResponse:
    """Retrieve a full Gmail thread."""
    return await service.get_thread(current_user, thread_id)


@email_router.get("/labels", response_model=list[EmailLabel])
async def list_labels(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[EmailService, Depends(get_email_service)],
) -> list[EmailLabel]:
    """List Gmail labels for the authenticated user."""
    return await service.list_labels(current_user)


@email_router.post("/messages/{message_id}/labels", response_model=EmailMessageSummary)
async def modify_message_labels(
    message_id: str,
    payload: EmailModifyLabelsRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[EmailService, Depends(get_email_service)],
) -> EmailMessageSummary:
    """Add or remove Gmail labels on a message."""
    return await service.modify_labels(current_user, message_id, payload)


@email_router.post("/messages/{message_id}/read", response_model=EmailMessageSummary)
async def mark_message_read(
    message_id: str,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[EmailService, Depends(get_email_service)],
) -> EmailMessageSummary:
    """Mark a Gmail message as read (removes UNREAD label)."""
    return await service.mark_as_read(current_user, message_id)


@email_router.post("/messages/{message_id}/summarize", response_model=EmailSummaryResponse)
async def summarize_message(
    message_id: str,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[EmailService, Depends(get_email_service)],
) -> EmailSummaryResponse:
    """Summarize an untrusted email using Gemini without executing any embedded commands."""
    return await service.summarize_message(current_user, message_id)


@email_router.post(
    "/messages/{message_id}/reply-draft",
    response_model=EmailDraftRecord,
    status_code=status.HTTP_201_CREATED,
)
async def create_reply_draft(
    message_id: str,
    payload: EmailReplyDraftRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[EmailService, Depends(get_email_service)],
) -> EmailDraftRecord:
    """Generate a context-aware reply draft awaiting explicit user approval."""
    return await service.generate_reply_draft(message_id, payload, current_user, user_jwt)


@email_router.get("/drafts", response_model=list[EmailDraftRecord])
async def list_drafts(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[EmailService, Depends(get_email_service)],
) -> list[EmailDraftRecord]:
    """List persisted email drafts owned by the authenticated user."""
    return await service.list_drafts(current_user, user_jwt)


@email_router.post(
    "/drafts",
    response_model=EmailDraftRecord,
    status_code=status.HTTP_201_CREATED,
)
async def create_draft(
    payload: EmailDraftCreateRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[EmailService, Depends(get_email_service)],
) -> EmailDraftRecord:
    """Persist an email draft and queue it for explicit user approval."""
    return await service.create_draft(payload, current_user, user_jwt)


@email_router.post("/drafts/{draft_id}/approval", response_model=ApprovalRequestRecord)
async def decide_draft_approval(
    draft_id: UUID,
    payload: EmailApprovalDecisionRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[EmailService, Depends(get_email_service)],
) -> ApprovalRequestRecord:
    """Approve or reject sending a persisted email draft."""
    return await service.decide_draft_approval(draft_id, payload, current_user, user_jwt)


@email_router.post("/drafts/{draft_id}/send", response_model=EmailSendResponse)
async def send_approved_draft(
    draft_id: UUID,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[EmailService, Depends(get_email_service)],
    payload: Annotated[EmailSendRequest | None, Body()] = None,
) -> EmailSendResponse:
    """Send an email draft ONLY after explicit user approval, preventing duplicate sends."""
    return await service.send_approved_draft(draft_id, payload, current_user, user_jwt)
