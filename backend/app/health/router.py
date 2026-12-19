from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel

from app.core.config import Settings
from app.core.dependencies import get_app_settings, get_health_registry
from app.health.checks import DependencyCheckResult, HealthRegistry

router = APIRouter(prefix="/health", tags=["Health"])


class LivenessResponse(BaseModel):
    status: Literal["alive"]
    service: str
    version: str


class StartupResponse(BaseModel):
    status: Literal["started", "starting"]
    service: str
    version: str


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    environment: str
    dependencies: list[DependencyCheckResult]


@router.get("/live", response_model=LivenessResponse, summary="Liveness probe")
async def liveness(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> LivenessResponse:
    """Confirm the FastAPI process is responsive."""
    return LivenessResponse(
        status="alive",
        service=settings.app_name,
        version=settings.app_version,
    )


@router.get("/startup", response_model=StartupResponse, summary="Startup probe")
async def startup(
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> StartupResponse:
    """Confirm application lifespan startup has completed."""
    started = bool(getattr(request.app.state, "started", False))
    if not started:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return StartupResponse(
        status="started" if started else "starting",
        service=settings.app_name,
        version=settings.app_version,
    )


@router.get("/ready", response_model=ReadinessResponse, summary="Readiness probe")
async def readiness(
    response: Response,
    settings: Annotated[Settings, Depends(get_app_settings)],
    registry: Annotated[HealthRegistry, Depends(get_health_registry)],
) -> ReadinessResponse:
    """Report dependency readiness without letting optional unconfigured services block startup."""
    results = await registry.run_all(settings)
    required_unhealthy = any(
        item.required and item.state not in {"healthy", "configured"} for item in results
    )
    if required_unhealthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status="not_ready" if required_unhealthy else "ready",
        environment=settings.environment,
        dependencies=results,
    )
