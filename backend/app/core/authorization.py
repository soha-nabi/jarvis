from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import Depends

from app.core.exceptions import ForbiddenError
from app.core.security import AuthenticatedUser, get_current_user
from app.observability.logger import get_logger

authz_logger = get_logger("app.security.authz")


def get_effective_roles(user: AuthenticatedUser) -> set[str]:
    """Derive authorization roles from verified JWT role and app_metadata only."""
    roles: set[str] = {user.role}
    app_role = user.app_metadata.get("role")
    if isinstance(app_role, str) and app_role.strip():
        roles.add(app_role.strip())
    app_roles = user.app_metadata.get("roles")
    if isinstance(app_roles, list):
        for r in app_roles:
            if isinstance(r, str) and r.strip():
                roles.add(r.strip())
    return roles


def require_roles(*allowed_roles: str) -> Callable[[AuthenticatedUser], AuthenticatedUser]:
    """Deny-by-default role dependency based on verified JWT claims."""
    allowed = set(allowed_roles)

    def _dependency(
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    ) -> AuthenticatedUser:
        user_roles = get_effective_roles(user)
        if not allowed or not (user_roles & allowed):
            authz_logger.warning(
                "authorization_denied_role",
                extra={"user_id": str(user.user_id), "required_roles": sorted(allowed)},
            )
            raise ForbiddenError("Insufficient permissions for this resource")

        authz_logger.info(
            "authorization_granted_role",
            extra={"user_id": str(user.user_id), "roles": sorted(user_roles)},
        )
        return user

    return _dependency


def enforce_resource_ownership(
    resource_owner_id: UUID | str,
    current_user: AuthenticatedUser,
    *,
    resource_name: str = "resource",
) -> None:
    """Explicitly enforce owner_id == current_user.user_id (even when using service_role)."""
    owner_uuid = (
        resource_owner_id
        if isinstance(resource_owner_id, UUID)
        else UUID(str(resource_owner_id))
    )
    if owner_uuid != current_user.user_id:
        authz_logger.warning(
            "authorization_denied_ownership",
            extra={
                "user_id": str(current_user.user_id),
                "resource": resource_name,
            },
        )
        raise ForbiddenError(f"You do not have permission to access this {resource_name}")

    authz_logger.info(
        "authorization_granted_ownership",
        extra={"user_id": str(current_user.user_id), "resource": resource_name},
    )
