import re
import secrets
from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

from app.agents.orchestrator import AgentOrchestrator
from app.core.exceptions import BadRequestError
from app.core.security import AuthenticatedUser
from app.core.webhook_security import DuplicateWebhookError, ReplayStore
from app.integrations.kipps_client import KippsClient, normalize_phone_e164
from app.observability.logger import get_logger
from app.repositories.kipps_n8n import KippsN8nRepository
from app.schemas.agent import AgentApprovalActionRequest, AgentMessageRequest
from app.schemas.kipps_n8n import (
    KippsCrmSyncRequest,
    KippsCrmSyncResponse,
    KippsInboundWebhookRequest,
    KippsInboundWebhookResponse,
    WhatsAppLinkResponse,
)

logger = get_logger("app.services.kipps")
_LINK_CODE_RE = re.compile(r"\bLINK\s+(\d{6})\b", re.IGNORECASE)
_APPROVAL_CMD_RE = re.compile(
    r"^\s*(APPROVE|REJECT)\s+([0-9a-fA-F-]{36})\s*$", re.IGNORECASE
)


class KippsService:
    """Kipps.AI WhatsApp & Voice integration, CRM sync, and identity mapping."""

    def __init__(
        self,
        repo: KippsN8nRepository,
        kipps_client: KippsClient,
        orchestrator: AgentOrchestrator,
        replay_store: ReplayStore,
    ) -> None:
        self._repo = repo
        self._kipps = kipps_client
        self._orchestrator = orchestrator
        self._replay = replay_store

    async def generate_link_code(
        self, user: AuthenticatedUser, user_jwt: str
    ) -> WhatsAppLinkResponse:
        code = str(100000 + secrets.randbelow(900000))
        expires_at = (datetime.now(UTC) + timedelta(minutes=15)).isoformat()
        await self._repo.upsert_pending_whatsapp_link(
            user.user_id, code, expires_at, user_jwt
        )
        return WhatsAppLinkResponse(
            status="pending",
            verification_code=code,
            code_expires_at=expires_at,
            instructions=f'Send "LINK {code}" from your WhatsApp number to verify ownership.',
        )

    async def revoke_link(self, user: AuthenticatedUser, user_jwt: str) -> None:
        await self._repo.revoke_whatsapp_link(user.user_id, user_jwt)

    async def get_link_status(
        self, user: AuthenticatedUser, user_jwt: str
    ) -> WhatsAppLinkResponse:
        row = await self._repo.get_whatsapp_link_for_user(user.user_id, user_jwt)
        if not row:
            return WhatsAppLinkResponse(status="unlinked")
        return WhatsAppLinkResponse(
            status=str(row.get("status") or "pending"),
            phone_e164=row.get("phone_e164"),
            verification_code=row.get("verification_code"),
            code_expires_at=row.get("code_expires_at"),
        )

    async def handle_inbound_webhook(
        self,
        payload: KippsInboundWebhookRequest,
        *,
        event_id: str | None = None,
    ) -> KippsInboundWebhookResponse:
        phone = normalize_phone_e164(payload.resolved_phone())
        if len(phone) < 8:
            raise BadRequestError("Valid sender phone number is required.")

        message = payload.resolved_message()
        if not message:
            raise BadRequestError("Inbound message or transcript cannot be empty.")

        dedup_key = event_id or f"kipps_in:{phone}:{hash(message)}"
        if self._replay.seen_or_record(dedup_key, 300):
            raise DuplicateWebhookError("Duplicate Kipps inbound webhook delivery")

        # 1. Account linking via cryptographic 6-digit code
        link_match = _LINK_CODE_RE.search(message)
        if link_match:
            return await self._process_link_command(
                code=link_match.group(1),
                phone=phone,
                display_name=payload.resolved_name() or None,
                channel=payload.channel,
            )

        # 2. Resolve verified owner strictly from trusted whatsapp_links
        owner_id = await self._repo.find_verified_owner_by_phone(phone)
        if owner_id is None:
            return KippsInboundWebhookResponse(
                ok=False,
                linked=False,
                channel=payload.channel,
                reply=(
                    "Your WhatsApp number is not linked yet. "
                    "Sign in to JARVIS, generate a link code, and send LINK <code>."
                ),
            )

        user = AuthenticatedUser(user_id=owner_id, role="authenticated")

        # 3. Approval / rejection command via WhatsApp with verified sender identity
        approval_match = _APPROVAL_CMD_RE.match(message)
        if approval_match:
            decision_raw = approval_match.group(1).lower()
            approval_id = UUID(approval_match.group(2))
            decision = "approve" if decision_raw == "approve" else "reject"
            updated = await self._orchestrator.decide_approval(
                approval_id,
                AgentApprovalActionRequest(decision=decision),  # type: ignore[arg-type]
                user,
                "",
            )
            return KippsInboundWebhookResponse(
                ok=True,
                linked=True,
                approval_decided=True,
                channel=payload.channel,
                reply=f"Approval {updated.id} marked as {updated.status}.",
            )

        # 4. Route through AgentOrchestrator with deterministic session per verified phone
        session_id = uuid5(NAMESPACE_URL, f"jarvis:whatsapp:{owner_id}:{phone}")
        agent_resp = await self._orchestrator.handle_message(
            AgentMessageRequest(
                message=message,
                session_id=session_id,
                timezone="Asia/Kolkata",
            ),
            user,
            "",
        )

        # 5. Update CRM stage to active after genuine AI action
        if agent_resp.outcomes:
            await self._repo.upsert_kipps_contact(
                owner_id,
                {
                    "phone_e164": phone,
                    "stage": (
                        "needs_attention"
                        if agent_resp.status == "awaiting_approval"
                        else "active"
                    ),
                    "tags": ["jarvis_user", "whatsapp_verified", f"channel_{payload.channel}"],
                    "custom_fields": {
                        "last_channel": payload.channel,
                        "last_execution_status": agent_resp.status,
                    },
                },
            )

        return KippsInboundWebhookResponse(
            ok=True,
            linked=True,
            channel=payload.channel,
            reply=agent_resp.reply,
            session_id=agent_resp.session_id,
            execution_id=agent_resp.execution_id,
        )

    async def _process_link_command(
        self,
        *,
        code: str,
        phone: str,
        display_name: str | None,
        channel: str,
    ) -> KippsInboundWebhookResponse:
        pending = await self._repo.find_pending_link_by_code(code)
        if not pending:
            return KippsInboundWebhookResponse(
                ok=False,
                linked=False,
                channel="voice" if channel == "voice" else "whatsapp",
                reply="Verification code not found or already used. Generate a new code in JARVIS.",
            )
        exp_raw = pending.get("code_expires_at")
        if exp_raw:
            exp_dt = datetime.fromisoformat(str(exp_raw).replace("Z", "+00:00"))
            if exp_dt < datetime.now(UTC):
                return KippsInboundWebhookResponse(
                    ok=False,
                    linked=False,
                    channel="voice" if channel == "voice" else "whatsapp",
                    reply="Verification code expired. Generate a fresh code in JARVIS.",
                )

        owner_id = UUID(str(pending["owner_id"]))
        await self._repo.mark_link_verified(UUID(str(pending["id"])), phone, display_name)
        await self._repo.upsert_kipps_contact(
            owner_id,
            {
                "phone_e164": phone,
                "first_name": display_name.split()[0] if display_name else None,
                "stage": "onboarded",
                "tags": ["jarvis_user", "whatsapp_verified"],
                "custom_fields": {"source": "whatsapp_link"},
            },
        )
        await self._kipps.trigger_workflow(
            {
                "phone": phone,
                "stage": "onboarded",
                "tags": ["jarvis_user", "whatsapp_verified"],
            },
            channel="whatsapp",
        )
        return KippsInboundWebhookResponse(
            ok=True,
            linked=True,
            channel="voice" if channel == "voice" else "whatsapp",
            reply="Your WhatsApp is now securely linked to JARVIS.",
        )

    async def sync_crm_contact(
        self,
        data: KippsCrmSyncRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> KippsCrmSyncResponse:
        link = await self._repo.get_whatsapp_link_for_user(user.user_id, user_jwt)
        phone = normalize_phone_e164(data.phone or (link.get("phone_e164") if link else "") or "")
        if len(phone) < 8:
            raise BadRequestError(
                "Provide a valid phone number with country code or link WhatsApp first."
            )

        dispatch = await self._kipps.trigger_workflow(
            {
                "phone": phone,
                "first_name": data.first_name,
                "last_name": data.last_name,
                "email": data.email or user.email,
                "stage": data.stage,
                "tags": data.tags,
                "template_name": data.template_name,
                **data.custom_fields,
            },
            channel=data.channel,
        )
        sync_status: str = (
            "unconfigured" if not dispatch.configured else ("synced" if dispatch.ok else "failed")
        )
        await self._repo.upsert_kipps_contact(
            user.user_id,
            {
                "phone_e164": phone,
                "first_name": data.first_name,
                "last_name": data.last_name,
                "email": data.email or user.email,
                "stage": data.stage,
                "tags": data.tags,
                "custom_fields": data.custom_fields,
                "last_synced_at": datetime.now(UTC).isoformat() if dispatch.ok else None,
                "last_sync_status": sync_status,
                "last_sync_error": dispatch.error,
            },
        )
        return KippsCrmSyncResponse(
            ok=dispatch.ok,
            configured=dispatch.configured,
            sync_status=sync_status,  # type: ignore[arg-type]
            stage=data.stage,
            tags=data.tags,
            channel=data.channel,
            error=dispatch.error,
        )
