from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.core.exceptions import BadRequestError
from app.observability.logger import get_logger
from app.core.security import AuthenticatedUser
from app.repositories.commitments import CommitmentRecord, CommitmentRepository
from app.schemas.tasks import (
    CommitmentPriority,
    CommitmentStatus,
    TaskCreateRequest,
    TaskFollowUpCreate,
    TaskUpdateRequest,
)
from app.services.memory_service import MemoryContextProvider

logger = get_logger("app.services.tasks")


class TaskService:
    """Business logic for JARVIS Task & Commitment Management."""

    def __init__(
        self,
        repository: CommitmentRepository,
        memory_provider: MemoryContextProvider | None = None,
    ) -> None:
        self._repo = repository
        self._memory = memory_provider

    async def list_tasks(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        status: CommitmentStatus | None = None,
        priority: CommitmentPriority | None = None,
        include_followups: bool = False,
    ) -> list[CommitmentRecord]:
        return await self._repo.list_for_user(
            user,
            user_jwt,
            status=status,
            priority=priority,
            include_followups=include_followups,
        )

    async def get_task(
        self,
        task_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        include_followups: bool = True,
    ) -> CommitmentRecord:
        return await self._repo.get_by_id_for_user(
            task_id,
            user,
            user_jwt,
            include_followups=include_followups,
        )

    async def create_task(
        self,
        data: TaskCreateRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CommitmentRecord:
        payload: dict[str, Any] = {
            "title": data.title,
            "details": data.details,
            "status": data.status,
            "priority": data.priority,
            "due_at": data.due_at.isoformat() if data.due_at is not None else None,
            "source": data.source,
            "completed_at": (
                datetime.now(UTC).isoformat() if data.status == "completed" else None
            ),
        }
        record = await self._repo.create_for_user(payload, user, user_jwt)

        if data.follow_up is not None:
            followup = await self._create_followup(record.id, data.follow_up, user, user_jwt)
            record.follow_ups.append(followup)
        elif data.due_at is not None:
            # A deadline without a reminder is just a date. Schedule one so the
            # commitment actually reaches her, unless the caller asked for their own.
            await self._schedule_default_reminder(record, user, user_jwt)

        return record

    async def update_task(
        self,
        task_id: UUID,
        data: TaskUpdateRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CommitmentRecord:
        updatable_fields = data.model_fields_set - {"follow_up"}
        if not updatable_fields and data.follow_up is None:
            raise BadRequestError("At least one field must be provided to update a task")

        payload: dict[str, Any] = {}
        if "title" in updatable_fields:
            payload["title"] = data.title
        if "details" in updatable_fields:
            payload["details"] = data.details
        if "priority" in updatable_fields:
            payload["priority"] = data.priority
        if "due_at" in updatable_fields:
            payload["due_at"] = data.due_at.isoformat() if data.due_at is not None else None
        if "status" in updatable_fields:
            payload["status"] = data.status
            if "completed_at" not in updatable_fields:
                payload["completed_at"] = (
                    datetime.now(UTC).isoformat() if data.status == "completed" else None
                )
        if "completed_at" in updatable_fields:
            payload["completed_at"] = (
                data.completed_at.isoformat() if data.completed_at is not None else None
            )

        if payload:
            record = await self._repo.update_for_user(task_id, payload, user, user_jwt)
        else:
            record = await self._repo.get_by_id_for_user(task_id, user, user_jwt)

        if data.follow_up is not None:
            followup = await self._create_followup(record.id, data.follow_up, user, user_jwt)
            record.follow_ups.append(followup)

        return record

    async def complete_task(
        self,
        task_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        completed_at: datetime | None = None,
    ) -> CommitmentRecord:
        ts = (completed_at or datetime.now(UTC)).isoformat()
        return await self._repo.update_for_user(
            task_id,
            {"status": "completed", "completed_at": ts},
            user,
            user_jwt,
        )

    async def delete_task(
        self,
        task_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> None:
        await self._repo.delete_for_user(task_id, user, user_jwt)

    async def _schedule_default_reminder(
        self,
        record: CommitmentRecord,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> None:
        if record.due_at is None:
            return
        from app.agents.time_parser import reminder_time

        try:
            send_at = reminder_time(record.due_at)
            await self._repo.create_followup_for_commitment(
                record.id,
                {
                    "template_name": "jarvis_commitment_reminder",
                    "channel": "whatsapp",
                    "scheduled_for": send_at.isoformat(),
                    "status": "scheduled",
                    "payload": {
                        "title": record.title,
                        "due_at": str(record.due_at),
                        "priority": record.priority,
                    },
                },
                user,
                user_jwt,
            )
        except Exception as exc:  # noqa: BLE001 - a reminder must never fail the task itself
            logger.warning(
                "default_reminder_schedule_failed",
                extra={"commitment_id": str(record.id), "error": f"{type(exc).__name__}: {exc}"},
            )

    async def _create_followup(
        self,
        commitment_id: UUID,
        follow_up: TaskFollowUpCreate,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> Any:
        followup_payload = {
            "template_name": follow_up.template_name,
            "channel": follow_up.channel,
            "scheduled_for": follow_up.scheduled_for.isoformat(),
            "payload": follow_up.payload,
        }
        return await self._repo.create_followup_for_commitment(
            commitment_id,
            followup_payload,
            user,
            user_jwt,
        )
