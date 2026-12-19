from typing import Protocol
from uuid import UUID

from pydantic import BaseModel


class WhatsAppLinkContract(BaseModel):
    """Contract for linking a Supabase user to a verified WhatsApp sender."""

    owner_id: UUID
    phone_e164: str | None = None
    verification_code: str | None = None
    status: str = "pending"


class ApprovalEnforcementContract(Protocol):
    """Contract enforcing explicit user approval before consequential external actions."""

    async def require_approved(self, approval_id: UUID, owner_id: UUID) -> None: ...
