from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.crypto import AesGcmTokenEncryptor
from app.core.dependencies import (
    get_agent_repository,
    get_calendar_event_repository,
    get_commitment_repository,
    get_email_repository,
    get_gemini_client,
    get_gmail_client,
    get_google_calendar_client,
    get_google_oauth_client,
    get_kipps_client,
    get_kipps_n8n_repository,
    get_linkup_provider,
    get_memory_repository,
    get_n8n_client,
    get_oauth_connection_repository,
    get_opportunity_repository,
    get_tavily_provider,
)
from app.core.security import AuthenticatedUser, get_current_user, get_raw_bearer_token
from app.core.webhook_security import InMemoryReplayStore
from app.integrations.kipps_client import KippsDispatchResult
from app.main import create_app
from app.schemas.kipps_n8n import ScheduledFollowupRecord
from tests.integration.test_agent_orchestrator import (
    InMemoryAgentRepository,
    MockOrchestratorGeminiClient,
)
from tests.integration.test_calendar_api import (
    InMemoryCalendarEventRepository,
    InMemoryOAuthConnectionRepository,
    MockGoogleCalendarClient,
    MockGoogleOAuthClient,
)
from tests.integration.test_email_api import InMemoryEmailRepository, MockGmailClient
from tests.integration.test_memory_api import InMemoryMemoryRepository
from tests.integration.test_tasks_api import InMemoryCommitmentRepository
from tests.integration.test_web_intelligence_api import (
    InMemoryOpportunityRepository,
    MockSearchProvider,
)


class InMemoryKippsN8nRepository:
    def __init__(self, commit_repo: InMemoryCommitmentRepository) -> None:
        self._commit_repo = commit_repo
        self.links: dict[UUID, dict[str, Any]] = {}
        self.contacts: dict[UUID, dict[str, Any]] = {}
        self.followups: dict[UUID, ScheduledFollowupRecord] = {}
        self.statuses: dict[tuple[UUID, str], dict[str, Any]] = {}

    async def upsert_pending_whatsapp_link(
        self, owner_id: UUID, code: str, expires_at: str, user_jwt: str
    ) -> dict[str, Any]:
        row = {
            "id": str(uuid4()),
            "owner_id": str(owner_id),
            "verification_code": code,
            "code_expires_at": expires_at,
            "status": "pending",
        }
        self.links[owner_id] = row
        return row

    async def revoke_whatsapp_link(self, owner_id: UUID, user_jwt: str) -> None:
        if owner_id in self.links:
            self.links[owner_id]["status"] = "revoked"

    async def get_whatsapp_link_for_user(
        self, owner_id: UUID, user_jwt: str | None = None
    ) -> dict[str, Any] | None:
        return self.links.get(owner_id)

    async def find_pending_link_by_code(self, code: str) -> dict[str, Any] | None:
        for row in self.links.values():
            if row.get("status") == "pending" and row.get("verification_code") == code:
                return row
        return None

    async def mark_link_verified(
        self, link_id: UUID, phone_e164: str, display_name: str | None
    ) -> None:
        for row in self.links.values():
            if str(row["id"]) == str(link_id):
                row["phone_e164"] = phone_e164
                row["display_name"] = display_name
                row["status"] = "verified"
                row["verification_code"] = None

    async def find_verified_owner_by_phone(self, phone_e164: str) -> UUID | None:
        for owner_id, row in self.links.items():
            if row.get("status") == "verified" and row.get("phone_e164") == phone_e164:
                return owner_id
        return None

    async def upsert_kipps_contact(
        self, owner_id: UUID, payload: dict[str, Any]
    ) -> dict[str, Any]:
        existing = self.contacts.get(owner_id, {})
        merged = {**existing, "owner_id": str(owner_id), **payload}
        self.contacts[owner_id] = merged
        return merged

    async def get_kipps_contact_for_user(
        self, owner_id: UUID, user_jwt: str | None = None
    ) -> dict[str, Any] | None:
        return self.contacts.get(owner_id)

    async def update_integration_status(
        self,
        owner_id: UUID,
        provider: str,
        connected: bool,
        label: str | None,
        error: str | None,
    ) -> None:
        self.statuses[(owner_id, provider)] = {
            "connected": connected,
            "account_label": label,
            "last_error": error,
        }

    async def list_followups_for_user(
        self, owner_id: UUID, user_jwt: str
    ) -> list[ScheduledFollowupRecord]:
        return [
            f.model_copy(deep=True)
            for f in self.followups.values()
            if f.owner_id == owner_id
        ]

    async def create_followup_for_user(
        self, payload: dict[str, Any], owner_id: UUID, user_jwt: str | None = None
    ) -> ScheduledFollowupRecord:
        rec = ScheduledFollowupRecord(
            id=uuid4(),
            owner_id=owner_id,
            commitment_id=(
                UUID(str(payload["commitment_id"]))
                if payload.get("commitment_id")
                else None
            ),
            template_name=payload["template_name"],
            template_approval_status=payload.get(
                "template_approval_status", "pending_meta_approval"
            ),
            channel=payload.get("channel", "whatsapp"),
            scheduled_for=payload["scheduled_for"],
            payload=dict(payload.get("payload") or {}),
            status=payload.get("status", "scheduled"),
            attempts=0,
        )
        self.followups[rec.id] = rec
        return rec.model_copy(deep=True)

    async def list_due_followups(
        self, now_iso: str, *, owner_id: UUID | None = None
    ) -> list[ScheduledFollowupRecord]:
        results = []
        for f in self.followups.values():
            if owner_id is not None and f.owner_id != owner_id:
                continue
            if f.status in ("scheduled", "awaiting_webhook_config") and f.scheduled_for <= now_iso:
                results.append(f.model_copy(deep=True))
        return results

    async def update_followup(self, followup_id: UUID, payload: dict[str, Any]) -> None:
        if followup_id in self.followups:
            self.followups[followup_id] = self.followups[followup_id].model_copy(update=payload)

    async def list_overdue_commitments(
        self, now_iso: str, *, owner_id: UUID | None = None
    ) -> list[dict[str, Any]]:
        res = []
        for c in self._commit_repo.items.values():
            if owner_id is not None and c.owner_id != owner_id:
                continue
            if c.status != "completed" and c.due_at and c.due_at <= now_iso:
                res.append({"id": str(c.id), "owner_id": str(c.owner_id), "title": c.title})
        return res

    async def list_active_verified_owners(self) -> list[UUID]:
        return [
            uid for uid, row in self.links.items() if row.get("status") == "verified"
        ]


class MockKippsClient:
    def __init__(self) -> None:
        self.configured = True
        self.fail_next = False
        self.dispatched: list[dict[str, Any]] = []

    async def verify_credentials(self) -> KippsDispatchResult:
        return KippsDispatchResult(ok=True, configured=True, status_code=200, body="ok")

    async def trigger_workflow(
        self, payload: dict[str, Any], *, channel: str = "whatsapp"
    ) -> KippsDispatchResult:
        if not self.configured:
            return KippsDispatchResult(ok=False, configured=False, error="Unconfigured")
        if self.fail_next:
            self.fail_next = False
            return KippsDispatchResult(
                ok=False, configured=True, status_code=502, error="Provider error"
            )
        self.dispatched.append({"channel": channel, **payload})
        return KippsDispatchResult(ok=True, configured=True, status_code=200, body={"ok": True})


class MockN8nClient:
    def __init__(self) -> None:
        self.is_configured = True
        self.triggered: list[dict[str, Any]] = []

    async def trigger_action(self, action: str, payload: dict[str, Any]) -> bool:
        self.triggered.append({"action": action, **payload})
        return True


def _setup_kipps_n8n_app() -> tuple[
    TestClient,
    list[AuthenticatedUser],
    InMemoryKippsN8nRepository,
    InMemoryCommitmentRepository,
    InMemoryEmailRepository,
    MockKippsClient,
    MockN8nClient,
    MockOrchestratorGeminiClient,
]:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment="test",
        kipps_webhook_secret="kipps-secret-123",  # noqa: S106
        n8n_webhook_secret="n8n-secret-123",  # noqa: S106
        gemini_api_key="test-gemini",  # noqa: S106
    )
    app = create_app(settings)
    app.state.replay_store = InMemoryReplayStore()
    encryptor = AesGcmTokenEncryptor("test-encryption-secret")

    commit_repo = InMemoryCommitmentRepository()
    cal_repo = InMemoryCalendarEventRepository()
    oauth_repo = InMemoryOAuthConnectionRepository(encryptor)
    email_repo = InMemoryEmailRepository()
    opp_repo = InMemoryOpportunityRepository()
    mem_repo = InMemoryMemoryRepository()
    agent_repo = InMemoryAgentRepository(email_repo)
    kipps_repo = InMemoryKippsN8nRepository(commit_repo)
    kipps_client = MockKippsClient()
    n8n_client = MockN8nClient()
    gemini = MockOrchestratorGeminiClient()

    user_a = AuthenticatedUser(user_id=uuid4(), email="a@example.com", role="authenticated")
    active_user = [user_a]

    app.dependency_overrides[get_current_user] = lambda: active_user[0]
    app.dependency_overrides[get_raw_bearer_token] = lambda: "test-jwt"
    app.dependency_overrides[get_commitment_repository] = lambda: commit_repo
    app.dependency_overrides[get_calendar_event_repository] = lambda: cal_repo
    app.dependency_overrides[get_oauth_connection_repository] = lambda: oauth_repo
    app.dependency_overrides[get_google_oauth_client] = lambda: MockGoogleOAuthClient()
    app.dependency_overrides[get_google_calendar_client] = lambda: MockGoogleCalendarClient()
    app.dependency_overrides[get_email_repository] = lambda: email_repo
    app.dependency_overrides[get_gmail_client] = lambda: MockGmailClient()
    app.dependency_overrides[get_opportunity_repository] = lambda: opp_repo
    app.dependency_overrides[get_tavily_provider] = lambda: MockSearchProvider("tavily")
    app.dependency_overrides[get_linkup_provider] = lambda: MockSearchProvider("linkup")
    app.dependency_overrides[get_memory_repository] = lambda: mem_repo
    app.dependency_overrides[get_agent_repository] = lambda: agent_repo
    app.dependency_overrides[get_gemini_client] = lambda: gemini
    app.dependency_overrides[get_kipps_n8n_repository] = lambda: kipps_repo
    app.dependency_overrides[get_kipps_client] = lambda: kipps_client
    app.dependency_overrides[get_n8n_client] = lambda: n8n_client

    return (
        TestClient(app),
        active_user,
        kipps_repo,
        commit_repo,
        email_repo,
        kipps_client,
        n8n_client,
        gemini,
    )


def test_unauthorized_webhooks_and_endpoints_rejected() -> None:
    client, _, _, _, _, _, _, _ = _setup_kipps_n8n_app()

    assert (
        client.post(
            "/api/v1/webhooks/kipps/inbound",
            json={"phone": "+919876543210", "message": "hello"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/webhooks/kipps/inbound",
            headers={"x-kipps-secret": "wrong"},
            json={"phone": "+919876543210", "message": "hello"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/automation/n8n/run",
            headers={"x-n8n-secret": "wrong"},
            json={"action": "all"},
        ).status_code
        == 401
    )


def test_whatsapp_link_orchestration_crm_sync_and_approval_via_whatsapp() -> None:
    (
        client,
        active_user,
        kipps_repo,
        commit_repo,
        _,
        kipps_client,
        _,
        gemini,
    ) = _setup_kipps_n8n_app()
    user_id = active_user[0].user_id

    # 1. Generate verification code
    link_res = client.post("/api/v1/kipps/whatsapp/link")
    assert link_res.status_code == 200
    code = link_res.json()["verification_code"]

    # 2. Unlinked phone cannot trigger actions
    unlinked = client.post(
        "/api/v1/webhooks/kipps/inbound",
        headers={"x-kipps-secret": "kipps-secret-123", "x-idempotency-key": "evt-1"},
        json={"phone": "+919876543210", "message": "Create task"},
    )
    assert unlinked.status_code == 200
    assert unlinked.json()["linked"] is False

    # 3. Verify link via LINK <code> -> sets CRM contact stage=onboarded
    linked = client.post(
        "/api/v1/webhooks/kipps/inbound",
        headers={"x-kipps-secret": "kipps-secret-123", "x-idempotency-key": "evt-2"},
        json={"phone": "+919876543210", "message": f"LINK {code}", "profile_name": "Soha Nabi"},
    )
    assert linked.status_code == 200
    assert linked.json()["linked"] is True
    assert kipps_repo.contacts[user_id]["stage"] == "onboarded"

    # Duplicate webhook delivery rejected with 409
    dup = client.post(
        "/api/v1/webhooks/kipps/inbound",
        headers={"x-kipps-secret": "kipps-secret-123", "x-idempotency-key": "evt-2"},
        json={"phone": "+919876543210", "message": f"LINK {code}"},
    )
    assert dup.status_code == 409

    # 4. Voice transcript routed through AgentOrchestrator -> CRM stage=needs_attention
    gemini.mode = "multi_tool"
    voice_in = client.post(
        "/api/v1/webhooks/kipps/inbound",
        headers={"x-kipps-secret": "kipps-secret-123", "x-idempotency-key": "evt-3"},
        json={
            "phone": "+919876543210",
            "transcript": "Prep AI Demo and draft email",
            "channel": "voice",
        },
    )
    assert voice_in.status_code == 200
    assert voice_in.json()["channel"] == "voice"
    assert len(commit_repo.items) == 1
    assert kipps_repo.contacts[user_id]["stage"] == "needs_attention"

    # 5. Approve pending action via WhatsApp
    approvals = client.get("/api/v1/agent/approvals").json()
    assert len(approvals) == 1
    approval_id = approvals[0]["id"]

    wa_approve = client.post(
        "/api/v1/webhooks/kipps/inbound",
        headers={"x-kipps-secret": "kipps-secret-123", "x-idempotency-key": "evt-4"},
        json={"phone": "+919876543210", "message": f"APPROVE {approval_id}"},
    )
    assert wa_approve.status_code == 200
    assert wa_approve.json()["approval_decided"] is True
    assert "approved" in wa_approve.json()["reply"]

    # 6. Manual CRM sync with tags, custom fields, stage transition & voice fallback
    crm = client.post(
        "/api/v1/kipps/crm/sync",
        json={
            "stage": "completed",
            "tags": ["jarvis_user", "hackathon_finalist"],
            "custom_fields": {"active_tasks": 1},
            "channel": "voice_fallback",
        },
    )
    assert crm.status_code == 200
    assert crm.json()["sync_status"] == "synced"
    assert crm.json()["stage"] == "completed"
    assert kipps_client.dispatched[-1]["channel"] == "voice_fallback"


def test_n8n_automations_templates_retries_and_overdue_reschedule() -> None:
    (
        client,
        active_user,
        kipps_repo,
        commit_repo,
        _,
        kipps_client,
        n8n_client,
        _,
    ) = _setup_kipps_n8n_app()
    user_id = active_user[0].user_id

    # Link verified WhatsApp
    kipps_repo.links[user_id] = {
        "id": str(uuid4()),
        "owner_id": str(user_id),
        "phone_e164": "919876543210",
        "status": "verified",
    }

    # Create overdue commitment
    past_due = (datetime.now(UTC) - timedelta(hours=2)).isoformat()
    task = client.post(
        "/api/v1/tasks",
        json={"title": "Submit project", "due_at": past_due},
    ).json()
    commit_repo.items[UUID(task["id"])] = commit_repo.items[UUID(task["id"])].model_copy(
        update={"due_at": past_due}
    )

    # Schedule pending-Meta-approval reminder & approved reminder
    past_sched = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    client.post(
        "/api/v1/automation/followups",
        json={
            "commitment_id": task["id"],
            "template_name": "jarvis_commitment_reminder",
            "template_approval_status": "pending_meta_approval",
            "scheduled_for": past_sched,
        },
    )
    client.post(
        "/api/v1/automation/followups",
        json={
            "commitment_id": task["id"],
            "template_name": "jarvis_completion_check",
            "template_approval_status": "approved",
            "scheduled_for": past_sched,
        },
    )

    # First run: provider fails on approved reminder -> attempts=1; pending template held
    kipps_client.fail_next = True
    run1 = client.post(
        "/api/v1/automation/n8n/run",
        headers={"x-n8n-secret": "n8n-secret-123"},
        json={"action": "all", "timezone": "Asia/Kolkata"},
    )
    assert run1.status_code == 200
    body1 = run1.json()
    assert body1["awaiting_template_approval"] == 1
    assert body1["failed"] == 1
    assert body1["overdue_reschedule_suggestions"] == 1
    assert len(n8n_client.triggered) == 1

    # Duplicate run on same day does not resend daily agenda or duplicate overdue checks
    run2 = client.post(
        "/api/v1/automation/n8n/run",
        headers={"x-n8n-secret": "n8n-secret-123"},
        json={"action": "all", "timezone": "Asia/Kolkata"},
    )
    assert run2.status_code == 200
    assert run2.json()["overdue_reschedule_suggestions"] == 0
    assert len(n8n_client.triggered) == 1
