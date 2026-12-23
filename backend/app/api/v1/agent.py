from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.agents.orchestrator import AgentOrchestrator
from app.core.dependencies import get_agent_orchestrator
from app.core.security import AuthenticatedUser, get_current_user, get_raw_bearer_token
from app.schemas.agent import (
    AgentApprovalActionRequest,
    AgentExecutionRecord,
    AgentMessageRequest,
    AgentMessageResponse,
    AgentSessionRecord,
    AgentSessionRenameRequest,
)
from app.schemas.email import ApprovalRequestRecord

agent_router = APIRouter(prefix="/agent", tags=["Agent Orchestrator"])


@agent_router.post("/message", response_model=AgentMessageResponse)
async def send_agent_message(
    payload: AgentMessageRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    orchestrator: Annotated[AgentOrchestrator, Depends(get_agent_orchestrator)],
) -> AgentMessageResponse:
    """Process a natural-language user message through the central JARVIS orchestrator."""
    return await orchestrator.handle_message(payload, current_user, user_jwt)


@agent_router.get("/sessions", response_model=list[AgentSessionRecord])
async def list_agent_sessions(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    orchestrator: Annotated[AgentOrchestrator, Depends(get_agent_orchestrator)],
) -> list[AgentSessionRecord]:
    """List conversation sessions owned by the authenticated user."""
    return await orchestrator.list_sessions(current_user, user_jwt)


@agent_router.get("/sessions/{session_id}", response_model=AgentSessionRecord)
async def get_agent_session(
    session_id: UUID,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    orchestrator: Annotated[AgentOrchestrator, Depends(get_agent_orchestrator)],
) -> AgentSessionRecord:
    """Fetch a single conversation session with strict ownership enforcement."""
    return await orchestrator.get_session(session_id, current_user, user_jwt)


@agent_router.patch("/sessions/{session_id}", response_model=AgentSessionRecord)
async def rename_agent_session(
    session_id: UUID,
    payload: AgentSessionRenameRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    orchestrator: Annotated[AgentOrchestrator, Depends(get_agent_orchestrator)],
) -> AgentSessionRecord:
    return await orchestrator.rename_session(session_id, payload.title, current_user, user_jwt)


@agent_router.delete("/sessions/{session_id}", status_code=204)
async def delete_agent_session(
    session_id: UUID,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    orchestrator: Annotated[AgentOrchestrator, Depends(get_agent_orchestrator)],
) -> None:
    await orchestrator.delete_session(session_id, current_user, user_jwt)


@agent_router.get("/executions/{execution_id}", response_model=AgentExecutionRecord)
async def get_agent_execution(
    execution_id: UUID,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    orchestrator: Annotated[AgentOrchestrator, Depends(get_agent_orchestrator)],
) -> AgentExecutionRecord:
    """Fetch execution status and outcomes for a specific orchestrator run."""
    return await orchestrator.get_execution(execution_id, current_user, user_jwt)


@agent_router.get("/approvals", response_model=list[ApprovalRequestRecord])
async def list_pending_approvals(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    orchestrator: Annotated[AgentOrchestrator, Depends(get_agent_orchestrator)],
) -> list[ApprovalRequestRecord]:
    """List pending high-risk action approvals for the authenticated user."""
    return await orchestrator.list_pending_approvals(current_user, user_jwt)


@agent_router.post("/approvals/{approval_id}", response_model=ApprovalRequestRecord)
async def decide_pending_approval(
    approval_id: UUID,
    payload: AgentApprovalActionRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    orchestrator: Annotated[AgentOrchestrator, Depends(get_agent_orchestrator)],
) -> ApprovalRequestRecord:
    """Approve or reject a pending high-risk action."""
    return await orchestrator.decide_approval(approval_id, payload, current_user, user_jwt)
