from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.security import SupabaseJWTVerifier
from app.core.webhook_security import InMemoryReplayStore
from app.health.checks import build_default_health_registry
from app.health.router import router as health_router
from app.integrations.supabase_client import SupabaseClient
from app.middleware.correlation import CorrelationMiddleware
from app.observability.logger import configure_logging, get_logger


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage application startup and graceful shutdown."""
    settings: Settings = app.state.settings
    logger = get_logger("app.lifecycle")

    supabase_client = SupabaseClient(settings)
    app.state.supabase_client = supabase_client
    app.state.jwt_verifier = SupabaseJWTVerifier(settings)
    app.state.replay_store = InMemoryReplayStore()
    app.state.rate_limiter = SlidingWindowRateLimiter(
        max_requests=settings.rate_limit_requests_per_minute,
        window_seconds=60,
    )
    app.state.health_registry = build_default_health_registry(supabase_client)
    app.state.started = True

    logger.info(
        "application_startup",
        extra={
            "app_name": settings.app_name,
            "version": settings.app_version,
            "environment": settings.environment,
            "supabase_configured": supabase_client.is_configured,
        },
    )
    try:
        yield
    finally:
        app.state.started = False
        await supabase_client.close()
        logger.info(
            "application_shutdown",
            extra={"app_name": settings.app_name, "version": settings.app_version},
        )


def create_app(settings: Settings | None = None) -> FastAPI:
    """Application factory for JARVIS FastAPI backend."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    application = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        description="WhatsApp-first autonomous personal intelligence backend.",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.started = False

    application.add_middleware(CorrelationMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_origin_regex=resolved_settings.cors_origin_regex or None,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Correlation-ID"],
    )

    register_exception_handlers(application)
    application.include_router(health_router)
    application.include_router(api_v1_router)

    return application


app = create_app()
