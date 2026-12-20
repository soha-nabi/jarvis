import math
import re
from datetime import UTC, datetime
from typing import Any, Literal, Protocol
from uuid import UUID

from app.core.exceptions import ExternalServiceError
from app.core.security import AuthenticatedUser
from app.integrations.gemini_client import GeminiClient
from app.repositories.memory import MemoryRepository, note_type_for_category
from app.schemas.memory import (
    ExtractedMemoryCandidate,
    MemoryCategory,
    MemoryContextRequest,
    MemoryContextResponse,
    MemoryCreateRequest,
    MemoryExtractRequest,
    MemoryExtractResponse,
    MemoryRecord,
    MemoryUpdateRequest,
    ScoredMemoryItem,
    contains_sensitive_secret,
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _normalize_text(text: str) -> str:
    return " ".join(_TOKEN_RE.findall(text.lower()))


def _tokenize(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (norm_a * norm_b)))


def _keyword_relevance(query: str, title: str, content: str) -> float:
    q_tokens = _tokenize(query)
    if not q_tokens:
        return 0.0
    doc_tokens = _tokenize(f"{title} {content}")
    if not doc_tokens:
        return 0.0
    overlap = len(q_tokens & doc_tokens) / len(q_tokens)
    q_norm = _normalize_text(query)
    doc_norm = _normalize_text(f"{title} {content}")
    phrase_bonus = 0.25 if q_norm and q_norm in doc_norm else 0.0
    return min(1.0, overlap + phrase_bonus)


def _recency_score(created_at: str | None) -> float:
    if not created_at:
        return 0.5
    try:
        dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        age_days = max(0.0, (datetime.now(UTC) - dt).total_seconds() / 86400.0)
        return math.exp(-age_days / 30.0)
    except ValueError:
        return 0.5


class MemoryContextProvider(Protocol):
    """Reusable interface for Task, Calendar, Email, Opportunity, and Agent services."""

    async def get_relevant_context(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
        query: str,
        *,
        categories: list[MemoryCategory] | None = None,
        limit: int = 5,
    ) -> MemoryContextResponse: ...


class MemoryService:
    """Persistent Personal Memory and Context Intelligence Engine."""

    def __init__(
        self,
        repository: MemoryRepository,
        gemini_client: GeminiClient,
    ) -> None:
        self._repo = repository
        self._gemini = gemini_client

    async def list_memories(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        category: MemoryCategory | None = None,
        include_superseded: bool = False,
    ) -> list[MemoryRecord]:
        items = await self._repo.list_for_user(
            user, user_jwt, include_superseded=include_superseded
        )
        if category is not None:
            items = [m for m in items if m.memory_category == category]
        return items

    async def get_memory(
        self,
        memory_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> MemoryRecord:
        return await self._repo.get_by_id_for_user(memory_id, user, user_jwt)

    async def create_memory(
        self,
        data: MemoryCreateRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> MemoryRecord:
        existing = await self._repo.list_for_user(user, user_jwt, include_superseded=False)
        norm_title = _normalize_text(data.topic_key or data.title)
        norm_content = _normalize_text(data.content)

        # Deduplication: return existing active memory if title + content match
        for item in existing:
            if (
                _normalize_text(item.title) == norm_title
                and _normalize_text(item.content) == norm_content
            ):
                return item

        embedding = await self._gemini.embed_text(f"{data.title}\n{data.content}")
        payload: dict[str, Any] = {
            "title": data.title,
            "content": data.content,
            "note_type": note_type_for_category(data.memory_category, data.note_type),
            "memory_category": data.memory_category,
            "importance": data.importance,
            "sensitivity": data.sensitivity,
            "status": "active",
            "embedding": embedding,
        }
        created = await self._repo.create_for_user(payload, user, user_jwt)

        # Contradiction / outdated handling: mark prior same-topic memory as superseded
        # instead of silently overwriting or deleting important history.
        for item in existing:
            if (
                item.id != created.id
                and _normalize_text(item.title) == norm_title
                and _normalize_text(item.content) != norm_content
            ):
                await self._repo.update_for_user(
                    item.id,
                    {"status": "superseded", "superseded_by": created.id},
                    user,
                    user_jwt,
                )

        return created

    async def update_memory(
        self,
        memory_id: UUID,
        data: MemoryUpdateRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> MemoryRecord:
        payload: dict[str, Any] = {}
        fields = data.model_fields_set
        if "title" in fields and data.title is not None:
            payload["title"] = data.title
        if "content" in fields and data.content is not None:
            payload["content"] = data.content
        if "note_type" in fields and data.note_type is not None:
            payload["note_type"] = data.note_type
        if "memory_category" in fields and data.memory_category is not None:
            payload["memory_category"] = data.memory_category
        if "importance" in fields and data.importance is not None:
            payload["importance"] = data.importance
        if "status" in fields and data.status is not None:
            payload["status"] = data.status

        return await self._repo.update_for_user(memory_id, payload, user, user_jwt)

    async def delete_memory(
        self,
        memory_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> None:
        await self._repo.delete_for_user(memory_id, user, user_jwt)

    async def extract_from_conversation(
        self,
        data: MemoryExtractRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> MemoryExtractResponse:
        candidates: list[ExtractedMemoryCandidate] = []
        if self._gemini.is_configured:
            try:
                raw = await self._gemini.extract_memories(data.conversation_text)
                for item in raw.get("memories") or []:
                    if not isinstance(item, dict):
                        continue
                    title = str(item.get("title") or "").strip()
                    content = str(item.get("content") or "").strip()
                    if not title or not content:
                        continue
                    if contains_sensitive_secret(title) or contains_sensitive_secret(content):
                        continue
                    cat = str(item.get("memory_category") or "fact")
                    if cat not in (
                        "long_term",
                        "conversation_context",
                        "preference",
                        "goal",
                        "fact",
                        "episodic",
                    ):
                        cat = "fact"
                    sens = "sensitive" if item.get("sensitivity") == "sensitive" else "standard"
                    imp_raw = item.get("importance", 0.6)
                    imp_val = float(imp_raw) if isinstance(imp_raw, (int, float)) else 0.6
                    imp = max(0.1, min(1.0, imp_val))
                    candidates.append(
                        ExtractedMemoryCandidate(
                            title=title[:250],
                            content=content[:8000],
                            memory_category=cat,  # type: ignore[arg-type]
                            importance=imp,
                            sensitivity=sens,  # type: ignore[arg-type]
                            replaces_topic=(
                                str(item["replaces_topic"])[:120]
                                if item.get("replaces_topic")
                                else None
                            ),
                        )
                    )
            except ExternalServiceError:
                candidates = []

        # Graceful degradation when AI is unavailable or returns nothing
        if not candidates and not contains_sensitive_secret(data.conversation_text):
            snippet = data.conversation_text.strip()[:500]
            candidates.append(
                ExtractedMemoryCandidate(
                    title="Conversation context",
                    content=snippet,
                    memory_category="conversation_context",
                    importance=0.5,
                    sensitivity="standard",
                )
            )

        saved: list[MemoryRecord] = []
        skipped_sensitive = 0
        if data.auto_save:
            for cand in candidates:
                if cand.sensitivity == "sensitive" and not data.consent_for_sensitive:
                    skipped_sensitive += 1
                    continue
                rec = await self.create_memory(
                    MemoryCreateRequest(
                        title=cand.title,
                        content=cand.content,
                        memory_category=cand.memory_category,
                        importance=cand.importance,
                        sensitivity=cand.sensitivity,
                        consent_granted=(
                            data.consent_for_sensitive if cand.sensitivity == "sensitive" else False
                        ),
                        topic_key=cand.replaces_topic,
                    ),
                    user,
                    user_jwt,
                )
                saved.append(rec)

        return MemoryExtractResponse(
            candidates=candidates,
            saved_memories=saved,
            skipped_sensitive_count=skipped_sensitive,
        )

    async def retrieve_context(
        self,
        data: MemoryContextRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> MemoryContextResponse:
        memories = await self._repo.list_for_user(
            user, user_jwt, include_superseded=data.include_superseded
        )
        if data.categories:
            allowed = set(data.categories)
            memories = [m for m in memories if m.memory_category in allowed]

        query_embedding = await self._gemini.embed_text(data.query)
        mode: Literal["semantic", "keyword"] = (
            "semantic"
            if query_embedding is not None and any(m.embedding for m in memories)
            else "keyword"
        )

        scored: list[ScoredMemoryItem] = []
        for mem in memories:
            if mem.status == "deleted":
                continue
            kw_score = _keyword_relevance(data.query, mem.title, mem.content)
            if mode == "semantic" and query_embedding and mem.embedding:
                sem_score = _cosine_similarity(query_embedding, mem.embedding)
                rel = max(sem_score, kw_score * 0.8)
            else:
                rel = kw_score

            rec = _recency_score(mem.created_at)
            imp = max(0.0, min(1.0, mem.importance))
            combined = round(0.55 * rel + 0.25 * rec + 0.20 * imp, 4)
            scored.append(
                ScoredMemoryItem(
                    memory=mem,
                    relevance_score=round(rel, 4),
                    recency_score=round(rec, 4),
                    importance_score=round(imp, 4),
                    combined_score=combined,
                    retrieval_mode=mode,
                )
            )

        scored.sort(key=lambda item: item.combined_score, reverse=True)
        return MemoryContextResponse(
            query=data.query,
            retrieval_mode=mode,
            memories=scored[: data.limit],
        )

    async def get_relevant_context(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
        query: str,
        *,
        categories: list[MemoryCategory] | None = None,
        limit: int = 5,
    ) -> MemoryContextResponse:
        return await self.retrieve_context(
            MemoryContextRequest(query=query, categories=categories, limit=limit),
            user,
            user_jwt,
        )
