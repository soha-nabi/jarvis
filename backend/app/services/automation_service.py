from datetime import UTC, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from app.core.security import AuthenticatedUser
from app.core.webhook_security import ReplayStore
from app.integrations.kipps_client import KippsClient
from app.integrations.n8n_client import N8nClient
from app.repositories.kipps_n8n import KippsN8nRepository
from app.schemas.kipps_n8n import (
    AutomationRunRequest,
    AutomationRunResponse,
    FollowUpScheduleRequest,
    KippsChannel,
    ScheduledFollowupRecord,
)

MAX_DELIVERY_ATTEMPTS = 3


class AutomationService:
    """Proactive n8n & Kipps follow-up automation (reminders, overdue checks, daily agenda)."""

    def __init__(
        self,
        repo: KippsN8nRepository,
        kipps_client: KippsClient,
        n8n_client: N8nClient,
        replay_store: ReplayStore,
    ) -> None:
        self._repo = repo
        self._kipps = kipps_client
        self._n8n = n8n_client
        self._replay = replay_store

    async def list_followups(
        self, user: AuthenticatedUser, user_jwt: str
    ) -> list[ScheduledFollowupRecord]:
        return await self._repo.list_followups_for_user(user.user_id, user_jwt)

    async def schedule_followup(
        self,
        data: FollowUpScheduleRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> ScheduledFollowupRecord:
        dedup_key = (
            f"sched:{user.user_id}:{data.commitment_id}:{data.template_name}:"
            f"{data.scheduled_for.isoformat()}"
        )
        if self._replay.seen_or_record(dedup_key, 3600):
            existing = await self._repo.list_followups_for_user(user.user_id, user_jwt)
            for item in existing:
                if (
                    item.commitment_id == data.commitment_id
                    and item.template_name == data.template_name
                ):
                    return item

        payload = {
            "commitment_id": str(data.commitment_id) if data.commitment_id else None,
            "template_name": data.template_name,
            "template_approval_status": data.template_approval_status,
            "channel": data.channel,
            "scheduled_for": data.scheduled_for.isoformat(),
            "status": "scheduled",
            "payload": {"timezone": data.timezone, **data.payload},
        }
        return await self._repo.create_followup_for_user(payload, user.user_id, user_jwt)

    async def run_automations(
        self,
        request: AutomationRunRequest,
        *,
        owner_id: UUID | None = None,
    ) -> AutomationRunResponse:
        now = datetime.now(UTC)
        now_iso = now.isoformat()
        res = AutomationRunResponse(action=request.action)

        if request.action in ("reminders", "all"):
            due_rows = await self._repo.list_due_followups(now_iso, owner_id=owner_id)
            res.checked += len(due_rows)
            for row in due_rows:
                await self._dispatch_followup_row(row, res, dry_run=request.dry_run)

        if request.action in ("overdue_checks", "all"):
            overdue = await self._repo.list_overdue_commitments(now_iso, owner_id=owner_id)
            for item in overdue:
                cid = item.get("id")
                uid_raw = item.get("owner_id")
                if not cid or not uid_raw:
                    continue
                dedup = f"overdue:{uid_raw}:{cid}:{now.date().isoformat()}"
                if self._replay.seen_or_record(dedup, 86400):
                    continue
                tz = ZoneInfo(request.timezone)
                suggested_start = (now.astimezone(tz) + timedelta(hours=2)).replace(
                    minute=0, second=0, microsecond=0
                )
                res.overdue_reschedule_suggestions += 1
                res.details.append(
                    {
                        "type": "overdue_check",
                        "commitment_id": cid,
                        "title": item.get("title"),
                        "suggested_reschedule_at": suggested_start.isoformat(),
                    }
                )
                if not request.dry_run:
                    await self._repo.create_followup_for_user(
                        {
                            "commitment_id": str(cid),
                            "template_name": "jarvis_completion_check",
                            "template_approval_status": "pending_meta_approval",
                            "channel": "whatsapp",
                            "scheduled_for": now_iso,
                            "status": "awaiting_template_approval",
                            "payload": {
                                "title": item.get("title"),
                                "suggested_reschedule_at": suggested_start.isoformat(),
                            },
                        },
                        UUID(str(uid_raw)),
                    )

        if request.action in ("daily_agenda", "all"):
            owners = [owner_id] if owner_id else await self._repo.list_active_verified_owners()
            for uid in owners:
                tz = ZoneInfo(request.timezone)
                today_local = now.astimezone(tz).date().isoformat()
                dedup = f"agenda:{uid}:{today_local}"
                if self._replay.seen_or_record(dedup, 86400):
                    continue
                if not request.dry_run and self._n8n.is_configured:
                    await self._n8n.trigger_action(
                        "daily_agenda",
                        {"owner_id": str(uid), "date": today_local, "timezone": request.timezone},
                    )
                res.details.append(
                    {"type": "daily_agenda", "owner_id": str(uid), "date": today_local}
                )

        return res

    async def _dispatch_followup_row(
        self,
        row: ScheduledFollowupRecord,
        res: AutomationRunResponse,
        *,
        dry_run: bool,
    ) -> None:
        if row.attempts >= MAX_DELIVERY_ATTEMPTS:
            res.failed += 1
            return

        if row.template_approval_status != "approved":
            res.awaiting_template_approval += 1
            if not dry_run:
                await self._repo.update_followup(
                    row.id,
                    {
                        "status": "awaiting_template_approval",
                        "last_error": f'Meta approval pending for "{row.template_name}".',
                    },
                )
            return

        link = await self._repo.get_whatsapp_link_for_user(row.owner_id)
        phone = link.get("phone_e164") if link and link.get("status") == "verified" else None
        if not phone:
            res.failed += 1
            if not dry_run:
                await self._repo.update_followup(
                    row.id,
                    {
                        "status": "failed",
                        "attempts": row.attempts + 1,
                        "last_error": "No verified WhatsApp number linked.",
                    },
                )
            return

        if dry_run:
            res.sent += 1
            return

        channel: KippsChannel = (
            "voice_fallback" if row.channel == "voice_fallback" else "whatsapp"
        )
        dispatch = await self._kipps.trigger_workflow(
            {
                "phone": phone,
                "template_name": row.template_name,
                **row.payload,
            },
            channel=channel,
        )
        if not dispatch.configured:
            res.awaiting_webhook_config += 1
            await self._repo.update_followup(
                row.id,
                {"status": "awaiting_webhook_config", "last_error": dispatch.error},
            )
            return

        if dispatch.ok:
            res.sent += 1
            await self._repo.update_followup(
                row.id,
                {
                    "status": "sent",
                    "attempts": row.attempts + 1,
                    "sent_at": datetime.now(UTC).isoformat(),
                    "last_error": None,
                },
            )
            await self._repo.upsert_kipps_contact(
                row.owner_id,
                {
                    "phone_e164": phone,
                    "stage": "follow_up_due",
                    "tags": ["jarvis_user", f"template_{row.template_name}"],
                    "custom_fields": {"last_template": row.template_name},
                },
            )
        else:
            res.failed += 1
            await self._repo.update_followup(
                row.id,
                {
                    "status": "failed",
                    "attempts": row.attempts + 1,
                    "last_error": dispatch.error,
                },
            )
