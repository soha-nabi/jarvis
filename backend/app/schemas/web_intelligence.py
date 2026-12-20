from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

OpportunityCategory = Literal[
    "hackathon",
    "grant",
    "scholarship",
    "job",
    "internship",
    "event",
    "general",
]
OpportunityType = Literal[
    "hackathon",
    "internship",
    "conference",
    "workshop",
    "competition",
    "networking_event",
    "general",
]
OpportunityStatus = Literal["new", "saved", "applied", "dismissed"]
SearchProviderName = Literal["tavily", "linkup"]


class SearchHit(BaseModel):
    title: str
    url: str
    snippet: str = ""
    score: float | None = None
    provider: SearchProviderName


class WebSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    max_results: int = Field(default=6, ge=1, le=15)
    search_depth: Literal["basic", "advanced"] = "basic"
    summarize: bool = True

    @field_validator("query")
    @classmethod
    def validate_query(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Search query cannot be empty")
        return stripped


class WebSearchResponse(BaseModel):
    query: str
    provider_used: SearchProviderName
    fallback_used: bool = False
    summary: str | None = None
    results: list[SearchHit] = Field(default_factory=list)


class ExtractedOpportunity(BaseModel):
    title: str
    description: str
    organizer: str = "unknown"
    location: str = "unknown"
    event_date: str = "unknown"
    registration_deadline: str = "unknown"
    eligibility: str = "unknown"
    registration_link: str = "unknown"
    source_url: str
    source_provider: SearchProviderName
    category: OpportunityCategory = "general"
    relevance_score: float | None = None


class OpportunityDiscoverRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    opportunity_type: OpportunityType = "general"
    preferences: str | None = Field(default=None, max_length=1000)
    max_results: int = Field(default=6, ge=1, le=15)
    save: bool = False

    @field_validator("query")
    @classmethod
    def validate_query(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Discovery query cannot be empty")
        return stripped


class SavedOpportunityRecord(BaseModel):
    id: UUID
    owner_id: UUID
    title: str
    summary: str | None = None
    url: str
    source_provider: str
    category: str
    deadline_at: str | None = None
    status: str
    relevance_score: float | None = None
    created_at: str | None = None
    updated_at: str | None = None


class OpportunityDiscoverResponse(BaseModel):
    ok: bool = True
    query: str
    provider_used: SearchProviderName
    fallback_used: bool = False
    summary: str | None = None
    opportunities: list[ExtractedOpportunity] = Field(default_factory=list)
    saved_records: list[SavedOpportunityRecord] = Field(default_factory=list)


class SaveOpportunityRequest(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    summary: str | None = Field(default=None, max_length=2000)
    url: str = Field(min_length=8, max_length=2048)
    source_provider: Literal["tavily", "linkup", "manual"] = "manual"
    category: OpportunityCategory = "general"
    deadline_at: datetime | None = None
    relevance_score: float | None = None


class ConvertOpportunityToCommitmentRequest(BaseModel):
    confirmed: bool = False
    title: str | None = Field(default=None, min_length=1, max_length=300)
    priority: Literal["low", "normal", "high"] = "normal"
    due_at: datetime | None = None
