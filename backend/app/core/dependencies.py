from typing import Annotated

from fastapi import Depends, Request

from app.agents.approval_policy import ApprovalPolicy
from app.agents.orchestrator import ActionExecutor, AgentOrchestrator, ExecutionPlanner
from app.agents.tool_registry import ToolRegistry, build_tool_registry
from app.core.config import Settings, get_settings
from app.core.crypto import AesGcmTokenEncryptor, TokenEncryptor
from app.core.exceptions import ExternalServiceError
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.webhook_security import InMemoryReplayStore, ReplayStore
from app.health.checks import HealthRegistry, build_default_health_registry
from app.integrations.gemini_client import GeminiClient
from app.integrations.gmail_client import GmailClient
from app.integrations.google_calendar import GoogleCalendarClient, GoogleOAuthClient
from app.integrations.kipps_client import KippsClient
from app.integrations.n8n_client import N8nClient
from app.integrations.supabase_client import SupabaseClient
from app.integrations.web_search import LinkupSearchProvider, TavilySearchProvider
from app.repositories.agent import AgentRepository, SupabaseAgentRepository
from app.repositories.calendar import (
    CalendarEventRepository,
    OAuthConnectionRepository,
    SupabaseCalendarEventRepository,
    SupabaseOAuthConnectionRepository,
)
from app.repositories.commitments import CommitmentRepository, SupabaseCommitmentRepository
from app.repositories.email import EmailRepository, SupabaseEmailRepository
from app.repositories.kipps_n8n import KippsN8nRepository, SupabaseKippsN8nRepository
from app.repositories.memory import MemoryRepository, SupabaseMemoryRepository
from app.repositories.opportunities import OpportunityRepository, SupabaseOpportunityRepository
from app.services.automation_service import AutomationService
from app.services.calendar_service import CalendarService
from app.services.email_service import EmailService
from app.services.google_oauth_service import GoogleOAuthService
from app.services.kipps_service import KippsService
from app.services.memory_service import MemoryService
from app.services.task_service import TaskService
from app.services.web_intelligence_service import WebIntelligenceService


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


def get_task_service(
    repo: Annotated[CommitmentRepository, Depends(get_commitment_repository)],
) -> TaskService:
    """Return TaskService wired to the app's CommitmentRepository."""
    return TaskService(repo)


def get_token_encryptor(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> TokenEncryptor | None:
    """Return the AES-256-GCM TokenEncryptor, or None when no key is configured.

    Returning None instead of raising keeps the rest of the app usable: chat,
    tasks, memory and web search do not need Google tokens. Only the Google
    connect flow reports the missing key, when it is actually used.
    """
    if not settings.has_secret(settings.token_encryption_key):
        return None
    return AesGcmTokenEncryptor(settings.token_encryption_key.get_secret_value())


def get_google_oauth_client(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> GoogleOAuthClient:
    return GoogleOAuthClient(settings)


def get_google_calendar_client() -> GoogleCalendarClient:
    return GoogleCalendarClient()


def get_oauth_connection_repository(
    client: Annotated[SupabaseClient, Depends(get_supabase_client)],
    encryptor: Annotated[TokenEncryptor | None, Depends(get_token_encryptor)],
) -> OAuthConnectionRepository:
    return SupabaseOAuthConnectionRepository(client, encryptor)


def get_calendar_event_repository(
    client: Annotated[SupabaseClient, Depends(get_supabase_client)],
) -> CalendarEventRepository:
    return SupabaseCalendarEventRepository(client)


def get_replay_store(request: Request) -> ReplayStore:
    """Return app-scoped ReplayStore for webhook replay protection."""
    store = getattr(request.app.state, "replay_store", None)
    if store is not None:
        return store  # type: ignore[no-any-return]
    return InMemoryReplayStore()


def get_google_oauth_service(
    settings: Annotated[Settings, Depends(get_app_settings)],
    oauth_client: Annotated[GoogleOAuthClient, Depends(get_google_oauth_client)],
    oauth_repo: Annotated[OAuthConnectionRepository, Depends(get_oauth_connection_repository)],
    replay_store: Annotated[ReplayStore, Depends(get_replay_store)],
) -> GoogleOAuthService:
    return GoogleOAuthService(settings, oauth_client, oauth_repo, replay_store)


def get_calendar_service(
    event_repo: Annotated[CalendarEventRepository, Depends(get_calendar_event_repository)],
    commitment_repo: Annotated[CommitmentRepository, Depends(get_commitment_repository)],
    oauth_service: Annotated[GoogleOAuthService, Depends(get_google_oauth_service)],
    google_client: Annotated[GoogleCalendarClient, Depends(get_google_calendar_client)],
) -> CalendarService:
    return CalendarService(event_repo, commitment_repo, oauth_service, google_client)


def get_gmail_client() -> GmailClient:
    return GmailClient()


def get_gemini_client(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> GeminiClient:
    return GeminiClient(settings)


def get_email_repository(
    client: Annotated[SupabaseClient, Depends(get_supabase_client)],
) -> EmailRepository:
    return SupabaseEmailRepository(client)


def get_email_service(
    email_repo: Annotated[EmailRepository, Depends(get_email_repository)],
    oauth_service: Annotated[GoogleOAuthService, Depends(get_google_oauth_service)],
    gmail_client: Annotated[GmailClient, Depends(get_gmail_client)],
    gemini_client: Annotated[GeminiClient, Depends(get_gemini_client)],
    replay_store: Annotated[ReplayStore, Depends(get_replay_store)],
) -> EmailService:
    return EmailService(email_repo, oauth_service, gmail_client, gemini_client, replay_store)


def get_tavily_provider(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> TavilySearchProvider:
    return TavilySearchProvider(settings)


def get_linkup_provider(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> LinkupSearchProvider:
    return LinkupSearchProvider(settings)


def get_opportunity_repository(
    client: Annotated[SupabaseClient, Depends(get_supabase_client)],
) -> OpportunityRepository:
    return SupabaseOpportunityRepository(client)


def get_memory_repository(
    client: Annotated[SupabaseClient, Depends(get_supabase_client)],
) -> MemoryRepository:
    return SupabaseMemoryRepository(client)


def get_memory_service(
    memory_repo: Annotated[MemoryRepository, Depends(get_memory_repository)],
    gemini_client: Annotated[GeminiClient, Depends(get_gemini_client)],
) -> MemoryService:
    return MemoryService(memory_repo, gemini_client)


def get_web_intelligence_service(
    tavily: Annotated[TavilySearchProvider, Depends(get_tavily_provider)],
    linkup: Annotated[LinkupSearchProvider, Depends(get_linkup_provider)],
    gemini_client: Annotated[GeminiClient, Depends(get_gemini_client)],
    opportunity_repo: Annotated[OpportunityRepository, Depends(get_opportunity_repository)],
    commitment_repo: Annotated[CommitmentRepository, Depends(get_commitment_repository)],
    memory_service: Annotated[MemoryService, Depends(get_memory_service)],
) -> WebIntelligenceService:
    return WebIntelligenceService(
        tavily,
        linkup,
        gemini_client,
        opportunity_repo,
        commitment_repo,
        memory_provider=memory_service,
    )


def get_agent_repository(
    request: Request,
    client: Annotated[SupabaseClient, Depends(get_supabase_client)],
) -> AgentRepository:
    repo = getattr(request.app.state, "agent_repository", None)
    if repo is not None:
        return repo  # type: ignore[no-any-return]
    new_repo = SupabaseAgentRepository(client)
    request.app.state.agent_repository = new_repo
    return new_repo


def get_tool_registry(
    task_service: Annotated[TaskService, Depends(get_task_service)],
    calendar_service: Annotated[CalendarService, Depends(get_calendar_service)],
    email_service: Annotated[EmailService, Depends(get_email_service)],
    web_service: Annotated[WebIntelligenceService, Depends(get_web_intelligence_service)],
    memory_service: Annotated[MemoryService, Depends(get_memory_service)],
) -> ToolRegistry:
    return build_tool_registry(
        task_service=task_service,
        calendar_service=calendar_service,
        email_service=email_service,
        web_service=web_service,
        memory_service=memory_service,
    )


def get_agent_orchestrator(
    gemini_client: Annotated[GeminiClient, Depends(get_gemini_client)],
    registry: Annotated[ToolRegistry, Depends(get_tool_registry)],
    memory_service: Annotated[MemoryService, Depends(get_memory_service)],
    agent_repo: Annotated[AgentRepository, Depends(get_agent_repository)],
    replay_store: Annotated[ReplayStore, Depends(get_replay_store)],
) -> AgentOrchestrator:
    planner = ExecutionPlanner(gemini_client, registry)
    executor = ActionExecutor(registry, ApprovalPolicy(), agent_repo, replay_store)
    return AgentOrchestrator(
        planner=planner,
        executor=executor,
        memory_provider=memory_service,
        agent_repo=agent_repo,
        replay_store=replay_store,
    )


def get_kipps_client(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> KippsClient:
    return KippsClient(settings)


def get_n8n_client(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> N8nClient:
    return N8nClient(settings)


def get_kipps_n8n_repository(
    client: Annotated[SupabaseClient, Depends(get_supabase_client)],
) -> KippsN8nRepository:
    return SupabaseKippsN8nRepository(client)


def get_kipps_service(
    repo: Annotated[KippsN8nRepository, Depends(get_kipps_n8n_repository)],
    kipps_client: Annotated[KippsClient, Depends(get_kipps_client)],
    orchestrator: Annotated[AgentOrchestrator, Depends(get_agent_orchestrator)],
    replay_store: Annotated[ReplayStore, Depends(get_replay_store)],
) -> KippsService:
    return KippsService(repo, kipps_client, orchestrator, replay_store)


def get_automation_service(
    repo: Annotated[KippsN8nRepository, Depends(get_kipps_n8n_repository)],
    kipps_client: Annotated[KippsClient, Depends(get_kipps_client)],
    n8n_client: Annotated[N8nClient, Depends(get_n8n_client)],
    replay_store: Annotated[ReplayStore, Depends(get_replay_store)],
) -> AutomationService:
    return AutomationService(repo, kipps_client, n8n_client, replay_store)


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
