from fastapi import Request

from app.core.config import Settings, get_settings
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.webhook_security import InMemoryReplayStore, ReplayStore
from app.health.checks import HealthRegistry, build_default_health_registry
from app.integrations.supabase_client import SupabaseClient
from app.repositories.commitments import CommitmentRepository, SupabaseCommitmentRepository


def get_app_settings(request: Request) -> Settings:
    """FastAPI dependency returning app-scoped Settings or cached default Settings."""
    settings = getattr(request.app.state, "settings", None)
    if isinstance(settings, Settings):
        return settings
    return get_settings()


def get_supabase_client(request: Request) -> SupabaseClient:
    """Return app-scoped SupabaseClient."""
    client = getattr(request.app.state, "supabase_client", None)
    if isinstance(client, SupabaseClient):
        return client
    return SupabaseClient(get_app_settings(request))


def get_commitment_repository(request: Request) -> CommitmentRepository:
    """Return CommitmentRepository backed by SupabaseClient."""
    return SupabaseCommitmentRepository(get_supabase_client(request))


def get_replay_store(request: Request) -> ReplayStore:
    """Return app-scoped ReplayStore for webhook replay protection."""
    store = getattr(request.app.state, "replay_store", None)
    if store is not None:
        return store  # type: ignore[no-any-return]
    return InMemoryReplayStore()


def get_rate_limiter(request: Request) -> SlidingWindowRateLimiter:
    """Return app-scoped rate limiter."""
    limiter = getattr(request.app.state, "rate_limiter", None)
    if isinstance(limiter, SlidingWindowRateLimiter):
        return limiter
    return SlidingWindowRateLimiter()


def get_health_registry(request: Request) -> HealthRegistry:
    """Return the app's registered HealthRegistry or a default instance."""
    registry = getattr(request.app.state, "health_registry", None)
    if isinstance(registry, HealthRegistry):
        return registry
    return build_default_health_registry()
