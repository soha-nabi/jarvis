from datetime import datetime
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

from app.core.exceptions import AppError, BadRequestError, ExternalServiceError
from app.core.security import AuthenticatedUser
from app.integrations.gemini_client import GeminiClient
from app.integrations.web_search import (
    SearchProvider,
    SearchProviderError,
    validate_safe_external_url,
)
from app.observability.logger import get_logger
from app.repositories.commitments import CommitmentRecord, CommitmentRepository
from app.repositories.opportunities import OpportunityRepository
from app.schemas.web_intelligence import (
    ConvertOpportunityToCommitmentRequest,
    ExtractedOpportunity,
    OpportunityCategory,
    OpportunityDiscoverRequest,
    OpportunityDiscoverResponse,
    OpportunityType,
    SavedOpportunityRecord,
    SaveOpportunityRequest,
    SearchHit,
    SearchProviderName,
    WebSearchRequest,
    WebSearchResponse,
)
from app.services.memory_service import MemoryContextProvider

logger = get_logger("app.services.web_intelligence")

_TYPE_TO_CATEGORY: dict[OpportunityType, OpportunityCategory] = {
    "hackathon": "hackathon",
    "internship": "internship",
    "conference": "event",
    "workshop": "event",
    "competition": "hackathon",
    "networking_event": "event",
    "general": "general",
}


def _normalize_url_key(url: str) -> str:
    parsed = urlparse(url.strip())
    path = parsed.path.rstrip("/")
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{path}{query}"


def _deduplicate_hits(hits: list[SearchHit]) -> list[SearchHit]:
    seen: set[str] = set()
    unique: list[SearchHit] = []
    for hit in hits:
        key = _normalize_url_key(hit.url)
        if key in seen:
            continue
        seen.add(key)
        unique.append(hit)
    return unique


def _safe_registration_link(raw_link: object, allowed_urls: set[str]) -> str:
    if not isinstance(raw_link, str):
        return "unknown"
    cleaned = raw_link.strip()
    if not cleaned or cleaned.lower() == "unknown":
        return "unknown"
    try:
        validated = validate_safe_external_url(cleaned)
    except BadRequestError:
        return "unknown"
    # Never allow fabricated registration links not present in retrieved sources
    if _normalize_url_key(validated) not in allowed_urls:
        return "unknown"
    return validated


class WebIntelligenceService:
    """Web Intelligence & Opportunity Discovery Engine with Strategy fallback."""

    def __init__(
        self,
        primary_provider: SearchProvider,
        fallback_provider: SearchProvider,
        gemini_client: GeminiClient,
        opportunity_repo: OpportunityRepository,
        commitment_repo: CommitmentRepository,
        memory_provider: MemoryContextProvider | None = None,
    ) -> None:
        self._primary = primary_provider
        self._fallback = fallback_provider
        self._gemini = gemini_client
        self._opp_repo = opportunity_repo
        self._commitment_repo = commitment_repo
        self._memory = memory_provider

    async def _execute_search(
        self,
        query: str,
        *,
        max_results: int,
        search_depth: str,
    ) -> tuple[list[SearchHit], SearchProviderName, bool]:
        if not self._primary.is_configured and not self._fallback.is_configured:
            raise ExternalServiceError(
                "WebSearch",
                "Neither TAVILY_API_KEY nor LINKUP_API_KEY is configured",
            )

        last_err: SearchProviderError | None = None
        if self._primary.is_configured:
            try:
                hits = await self._primary.search(
                    query, max_results=max_results, search_depth=search_depth
                )
                return _deduplicate_hits(hits), self._primary.provider_name, False
            except SearchProviderError as exc:
                last_err = exc
                logger.warning(
                    "web_search_primary_failed",
                    extra={
                        "provider": self._primary.provider_name,
                        "rate_limited": exc.rate_limited,
                    },
                )

        if self._fallback.is_configured:
            try:
                hits = await self._fallback.search(
                    query, max_results=max_results, search_depth=search_depth
                )
                fallback_used = self._primary.is_configured
                return _deduplicate_hits(hits), self._fallback.provider_name, fallback_used
            except SearchProviderError as exc:
                last_err = exc
                logger.warning(
                    "web_search_fallback_failed",
                    extra={
                        "provider": self._fallback.provider_name,
                        "rate_limited": exc.rate_limited,
                    },
                )

        if last_err and last_err.rate_limited:
            raise AppError(last_err.message, status_code=429, code="rate_limited")
        raise ExternalServiceError(
            "WebSearch", last_err.message if last_err else "Search failed"
        )

    async def search(self, data: WebSearchRequest) -> WebSearchResponse:
        hits, provider_used, fallback_used = await self._execute_search(
            data.query,
            max_results=data.max_results,
            search_depth=data.search_depth,
        )
        summary: str | None = None
        if data.summarize and hits and self._gemini.is_configured:
            try:
                ai_res = await self._gemini.summarize_web_results(
                    query=data.query,
                    hits=[h.model_dump() for h in hits],
                )
                raw_sum = ai_res.get("summary")
                if isinstance(raw_sum, str) and raw_sum.strip():
                    summary = raw_sum.strip()
            except ExternalServiceError:
                summary = None

        return WebSearchResponse(
            query=data.query,
            provider_used=provider_used,
            fallback_used=fallback_used,
            summary=summary,
            results=hits,
        )

    async def discover_opportunities(
        self,
        data: OpportunityDiscoverRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> OpportunityDiscoverResponse:
        effective_query = (
            data.query
            if data.opportunity_type == "general"
            else f"{data.query} {data.opportunity_type.replace('_', ' ')}"
        )
        hits, provider_used, fallback_used = await self._execute_search(
            effective_query,
            max_results=data.max_results,
            search_depth="basic",
        )

        category = _TYPE_TO_CATEGORY.get(data.opportunity_type, "general")
        hit_by_url = {_normalize_url_key(h.url): h for h in hits}
        allowed_urls = set(hit_by_url.keys())

        summary: str | None = None
        extracted: list[ExtractedOpportunity] = []

        effective_preferences = data.preferences
        if not effective_preferences and self._memory is not None:
            try:
                mem_ctx = await self._memory.get_relevant_context(
                    user,
                    user_jwt,
                    data.query,
                    categories=["preference", "goal"],
                    limit=3,
                )
                if mem_ctx.memories:
                    effective_preferences = "; ".join(
                        f"{m.memory.title}: {m.memory.content[:120]}"
                        for m in mem_ctx.memories
                    )
            except Exception:
                effective_preferences = data.preferences

        if hits and self._gemini.is_configured:
            try:
                ai_res = await self._gemini.extract_and_rank_opportunities(
                    query=data.query,
                    opportunity_type=data.opportunity_type,
                    preferences=effective_preferences,
                    hits=[h.model_dump() for h in hits],
                )
                if isinstance(ai_res.get("summary"), str):
                    summary = str(ai_res["summary"]).strip() or None
                raw_opps = ai_res.get("opportunities")
                if isinstance(raw_opps, list):
                    for item in raw_opps:
                        if not isinstance(item, dict):
                            continue
                        src_url = str(item.get("source_url") or "").strip()
                        matched_hit = (
                            hit_by_url.get(_normalize_url_key(src_url)) if src_url else None
                        )
                        if matched_hit is None:
                            continue
                        score_raw = item.get("relevance_score")
                        extracted.append(
                            ExtractedOpportunity(
                                title=str(item.get("title") or matched_hit.title)[:300],
                                description=str(
                                    item.get("description") or matched_hit.snippet
                                )[:2000],
                                organizer=str(item.get("organizer") or "unknown"),
                                location=str(item.get("location") or "unknown"),
                                event_date=str(item.get("event_date") or "unknown"),
                                registration_deadline=str(
                                    item.get("registration_deadline") or "unknown"
                                ),
                                eligibility=str(item.get("eligibility") or "unknown"),
                                registration_link=_safe_registration_link(
                                    item.get("registration_link"), allowed_urls
                                ),
                                source_url=matched_hit.url,
                                source_provider=matched_hit.provider,
                                category=category,
                                relevance_score=(
                                    float(score_raw)
                                    if isinstance(score_raw, (int, float))
                                    else matched_hit.score
                                ),
                            )
                        )
            except ExternalServiceError:
                extracted = []

        if not extracted:
            for hit in hits:
                extracted.append(
                    ExtractedOpportunity(
                        title=hit.title,
                        description=hit.snippet,
                        source_url=hit.url,
                        source_provider=hit.provider,
                        category=category,
                        relevance_score=hit.score,
                    )
                )

        # Deduplicate extracted opportunities by source_url
        seen_urls: set[str] = set()
        deduped: list[ExtractedOpportunity] = []
        for opp in extracted:
            key = _normalize_url_key(opp.source_url)
            if key in seen_urls:
                continue
            seen_urls.add(key)
            deduped.append(opp)

        saved_records: list[SavedOpportunityRecord] = []
        if data.save and deduped:
            for opp in deduped:
                deadline_iso: str | None = None
                if opp.registration_deadline != "unknown":
                    try:
                        deadline_iso = datetime.fromisoformat(
                            opp.registration_deadline.replace("Z", "+00:00")
                        ).isoformat()
                    except ValueError:
                        deadline_iso = None
                saved = await self._opp_repo.create_for_user(
                    {
                        "title": opp.title,
                        "summary": opp.description[:1500] if opp.description else None,
                        "url": opp.source_url,
                        "source_provider": opp.source_provider,
                        "category": opp.category,
                        "deadline_at": deadline_iso,
                        "status": "new",
                        "relevance_score": opp.relevance_score,
                    },
                    user,
                    user_jwt,
                )
                saved_records.append(saved)

        return OpportunityDiscoverResponse(
            ok=True,
            query=data.query,
            provider_used=provider_used,
            fallback_used=fallback_used,
            summary=summary,
            opportunities=deduped,
            saved_records=saved_records,
        )

    async def list_saved_opportunities(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        category: str | None = None,
        status: str | None = None,
    ) -> list[SavedOpportunityRecord]:
        return await self._opp_repo.list_for_user(
            user, user_jwt, category=category, status=status
        )

    async def save_opportunity(
        self,
        data: SaveOpportunityRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> SavedOpportunityRecord:
        safe_url = validate_safe_external_url(data.url)
        payload: dict[str, Any] = {
            "title": data.title.strip(),
            "summary": data.summary,
            "url": safe_url,
            "source_provider": data.source_provider,
            "category": data.category,
            "deadline_at": data.deadline_at.isoformat() if data.deadline_at else None,
            "status": "saved",
            "relevance_score": data.relevance_score,
        }
        return await self._opp_repo.create_for_user(payload, user, user_jwt)

    async def convert_opportunity_to_commitment(
        self,
        opportunity_id: UUID,
        data: ConvertOpportunityToCommitmentRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CommitmentRecord:
        if not data.confirmed:
            raise BadRequestError(
                "User confirmation is required before converting an opportunity into a commitment"
            )
        opp = await self._opp_repo.get_by_id_for_user(opportunity_id, user, user_jwt)
        due_iso = data.due_at.isoformat() if data.due_at else opp.deadline_at
        commitment = await self._commitment_repo.create_for_user(
            {
                "title": (data.title or opp.title).strip(),
                "details": f"{opp.summary or ''}\nSource: {opp.url}".strip(),
                "status": "planned",
                "priority": data.priority,
                "due_at": due_iso,
                "source": "jarvis",
            },
            user,
            user_jwt,
        )
        await self._opp_repo.update_for_user(
            opportunity_id, {"status": "saved"}, user, user_jwt
        )
        return commitment
