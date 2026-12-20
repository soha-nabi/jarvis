from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.core.dependencies import get_web_intelligence_service
from app.core.security import AuthenticatedUser, get_current_user, get_raw_bearer_token
from app.repositories.commitments import CommitmentRecord
from app.schemas.web_intelligence import (
    ConvertOpportunityToCommitmentRequest,
    OpportunityCategory,
    OpportunityDiscoverRequest,
    OpportunityDiscoverResponse,
    OpportunityStatus,
    SavedOpportunityRecord,
    SaveOpportunityRequest,
    WebSearchRequest,
    WebSearchResponse,
)
from app.services.web_intelligence_service import WebIntelligenceService

web_router = APIRouter(prefix="/web", tags=["Web Intelligence"])


@web_router.post("/search", response_model=WebSearchResponse)
async def search_web(
    payload: WebSearchRequest,
    _current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[WebIntelligenceService, Depends(get_web_intelligence_service)],
) -> WebSearchResponse:
    """Run web search using Tavily primary and Linkup fallback."""
    return await service.search(payload)


@web_router.post("/opportunities/discover", response_model=OpportunityDiscoverResponse)
async def discover_opportunities(
    payload: OpportunityDiscoverRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[WebIntelligenceService, Depends(get_web_intelligence_service)],
) -> OpportunityDiscoverResponse:
    """Discover, extract, rank, and optionally save structured opportunities."""
    return await service.discover_opportunities(payload, current_user, user_jwt)


@web_router.get("/opportunities", response_model=list[SavedOpportunityRecord])
async def list_saved_opportunities(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[WebIntelligenceService, Depends(get_web_intelligence_service)],
    category: OpportunityCategory | None = None,
    opp_status: OpportunityStatus | None = None,
) -> list[SavedOpportunityRecord]:
    """List saved opportunities owned by the authenticated user."""
    return await service.list_saved_opportunities(
        current_user, user_jwt, category=category, status=opp_status
    )


@web_router.post(
    "/opportunities",
    response_model=SavedOpportunityRecord,
    status_code=status.HTTP_201_CREATED,
)
async def save_opportunity(
    payload: SaveOpportunityRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[WebIntelligenceService, Depends(get_web_intelligence_service)],
) -> SavedOpportunityRecord:
    """Explicitly save an opportunity with SSRF-safe URL validation."""
    return await service.save_opportunity(payload, current_user, user_jwt)


@web_router.post(
    "/opportunities/{opportunity_id}/convert-to-commitment",
    response_model=CommitmentRecord,
    status_code=status.HTTP_201_CREATED,
)
async def convert_opportunity_to_commitment(
    opportunity_id: UUID,
    payload: ConvertOpportunityToCommitmentRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
    service: Annotated[WebIntelligenceService, Depends(get_web_intelligence_service)],
) -> CommitmentRecord:
    """Convert a saved opportunity deadline into a personal commitment after user confirmation."""
    return await service.convert_opportunity_to_commitment(
        opportunity_id, payload, current_user, user_jwt
    )
