from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from app.core.dependencies import get_memory_service
from app.core.security import AuthenticatedUser, get_current_user, get_raw_bearer_token
from app.schemas.memory import (
    MemoryCategory,
    MemoryContextRequest,
    MemoryContextResponse,
    MemoryCreateRequest,
    MemoryExtractRequest,
    MemoryExtractResponse,
    MemoryRecord,
    MemoryUpdateRequest,
)
from app.services.memory_service import MemoryService

memory_router = APIRouter(prefix="/memory", tags=["Memory"])


@memory_router.post(
    "",
    response_model=MemoryRecord,
    status_code=status.HTTP_201_CREATED,
)
async def create_memory(
    payload: MemoryCreateRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> MemoryRecord:
    """Create a personal memory with secret filtering, deduplication, and contradiction tracking."""
    return await service.create_memory(payload, current_user, user_jwt)


@memory_router.get("", response_model=list[MemoryRecord])
async def list_memories(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
    category: MemoryCategory | None = None,
    include_superseded: bool = False,
) -> list[MemoryRecord]:
    """List personal memories owned by the authenticated user."""
    return await service.list_memories(
        current_user,
        user_jwt,
        category=category,
        include_superseded=include_superseded,
    )


@memory_router.get("/{memory_id}", response_model=MemoryRecord)
async def get_memory(
    memory_id: UUID,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> MemoryRecord:
    """Retrieve a single memory owned by the authenticated user."""
    return await service.get_memory(memory_id, current_user, user_jwt)


@memory_router.patch("/{memory_id}", response_model=MemoryRecord)
async def update_memory(
    memory_id: UUID,
    payload: MemoryUpdateRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> MemoryRecord:
    """Review or correct a stored memory."""
    return await service.update_memory(memory_id, payload, current_user, user_jwt)


@memory_router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(
    memory_id: UUID,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> Response:
    """Delete a stored memory so it is excluded from all future retrieval."""
    await service.delete_memory(memory_id, current_user, user_jwt)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@memory_router.post("/extract", response_model=MemoryExtractResponse)
async def extract_memories(
    payload: MemoryExtractRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> MemoryExtractResponse:
    """Extract structured personal memories from untrusted conversation text."""
    return await service.extract_from_conversation(payload, current_user, user_jwt)


@memory_router.post("/context", response_model=MemoryContextResponse)
async def retrieve_memory_context(
    payload: MemoryContextRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> MemoryContextResponse:
    """Retrieve ranked relevant memories (semantic with keyword fallback)."""
    return await service.retrieve_context(payload, current_user, user_jwt)
