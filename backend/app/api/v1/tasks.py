from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Response, status

from app.core.dependencies import get_task_service
from app.core.security import AuthenticatedUser, get_current_user, get_raw_bearer_token
from app.repositories.commitments import CommitmentRecord
from app.schemas.tasks import (
    CommitmentPriority,
    CommitmentStatus,
    TaskCompleteRequest,
    TaskCreateRequest,
    TaskUpdateRequest,
)
from app.services.task_service import TaskService

tasks_router = APIRouter(prefix="/tasks", tags=["Tasks"])


@tasks_router.post(
    "",
    response_model=CommitmentRecord,
    status_code=status.HTTP_201_CREATED,
)
async def create_task(
    payload: TaskCreateRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[TaskService, Depends(get_task_service)],
) -> CommitmentRecord:
    """Create a new personal commitment/task for the authenticated user."""
    return await service.create_task(payload, current_user, user_jwt)


@tasks_router.get(
    "",
    response_model=list[CommitmentRecord],
)
async def list_tasks(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[TaskService, Depends(get_task_service)],
    task_status: Annotated[CommitmentStatus | None, Query(alias="status")] = None,
    priority: CommitmentPriority | None = None,
    include_followups: bool = False,
) -> list[CommitmentRecord]:
    """List personal commitments/tasks owned by the authenticated user."""
    return await service.list_tasks(
        current_user,
        user_jwt,
        status=task_status,
        priority=priority,
        include_followups=include_followups,
    )


@tasks_router.get(
    "/{task_id}",
    response_model=CommitmentRecord,
)
async def get_task(
    task_id: UUID,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[TaskService, Depends(get_task_service)],
    include_followups: bool = True,
) -> CommitmentRecord:
    """Fetch a single personal commitment/task owned by the authenticated user."""
    return await service.get_task(
        task_id,
        current_user,
        user_jwt,
        include_followups=include_followups,
    )


@tasks_router.patch(
    "/{task_id}",
    response_model=CommitmentRecord,
)
async def update_task(
    task_id: UUID,
    payload: TaskUpdateRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[TaskService, Depends(get_task_service)],
) -> CommitmentRecord:
    """Update fields on a personal commitment/task owned by the authenticated user."""
    return await service.update_task(task_id, payload, current_user, user_jwt)


@tasks_router.post(
    "/{task_id}/complete",
    response_model=CommitmentRecord,
)
async def complete_task(
    task_id: UUID,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[TaskService, Depends(get_task_service)],
    payload: Annotated[TaskCompleteRequest | None, Body()] = None,
) -> CommitmentRecord:
    """Mark a personal commitment/task as completed."""
    completed_at = payload.completed_at if payload is not None else None
    return await service.complete_task(
        task_id,
        current_user,
        user_jwt,
        completed_at=completed_at,
    )


@tasks_router.delete(
    "/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_task(
    task_id: UUID,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[TaskService, Depends(get_task_service)],
) -> Response:
    """Delete a personal commitment/task owned by the authenticated user."""
    await service.delete_task(task_id, current_user, user_jwt)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
