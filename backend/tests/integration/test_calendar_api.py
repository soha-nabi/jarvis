from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.crypto import AesGcmTokenEncryptor
from app.core.dependencies import (
    get_calendar_event_repository,
    get_commitment_repository,
    get_google_calendar_client,
    get_google_oauth_client,
    get_oauth_connection_repository,
)
from app.core.security import AuthenticatedUser, get_current_user, get_raw_bearer_token
from app.core.webhook_security import InMemoryReplayStore
from app.integrations.google_calendar import (
    GoogleOAuthRevokedError,
    GoogleTokenExpiredError,
)
from app.main import create_app
from app.repositories.calendar import DecryptedOAuthConnection
from app.schemas.calendar import CalendarEventRecord
from tests.integration.test_tasks_api import InMemoryCommitmentRepository


class InMemoryOAuthConnectionRepository:
    def __init__(self, encryptor: AesGcmTokenEncryptor) -> None:
        self._encryptor = encryptor
        self.raw_rows: dict[UUID, dict[str, Any]] = {}
        self.statuses: dict[UUID, dict[str, Any]] = {}

    async def get_google_connection(self, owner_id: UUID) -> DecryptedOAuthConnection | None:
        row = self.raw_rows.get(owner_id)
        if not row:
            return None
        return DecryptedOAuthConnection(
            owner_id=owner_id,
            google_email=row.get("google_email"),
            scopes=list(row.get("scopes") or []),
            access_token=(
                self._encryptor.decrypt(row["access_token_encrypted"])
                if row.get("access_token_encrypted")
                else None
            ),
            refresh_token=(
                self._encryptor.decrypt(row["refresh_token_encrypted"])
                if row.get("refresh_token_encrypted")
                else None
            ),
            expires_at=row.get("expires_at"),
        )

    async def upsert_google_connection(
        self,
        owner_id: UUID,
        *,
        google_email: str | None,
        scopes: list[str],
        access_token: str,
        refresh_token: str | None,
        expires_at: str,
    ) -> None:
        existing = self.raw_rows.get(owner_id, {})
        self.raw_rows[owner_id] = {
            "owner_id": str(owner_id),
            "google_email": google_email,
            "scopes": scopes,
            "access_token_encrypted": self._encryptor.encrypt(access_token),
            "refresh_token_encrypted": (
                self._encryptor.encrypt(refresh_token)
                if refresh_token
                else existing.get("refresh_token_encrypted")
            ),
            "expires_at": expires_at,
        }

    async def delete_google_connection(self, owner_id: UUID) -> None:
        self.raw_rows.pop(owner_id, None)

    async def update_integration_status(
        self,
        owner_id: UUID,
        *,
        connected: bool,
        account_label: str | None,
        scopes: list[str],
        last_error: str | None = None,
    ) -> None:
        self.statuses[owner_id] = {
            "provider": "google_calendar",
            "connected": connected,
            "account_label": account_label,
            "scopes": scopes,
            "last_error": last_error,
        }

    async def get_integration_status(
        self, owner_id: UUID, provider: str = "google_calendar"
    ) -> dict[str, Any] | None:
        return self.statuses.get(owner_id)


class InMemoryCalendarEventRepository:
    def __init__(self) -> None:
        self.items: dict[UUID, CalendarEventRecord] = {}

    async def list_for_user(
        self,
        user: AuthenticatedUser,
        user_jwt: str,
        *,
        include_cancelled: bool = False,
    ) -> list[CalendarEventRecord]:
        results = [
            ev.model_copy(deep=True)
            for ev in self.items.values()
            if ev.owner_id == user.user_id and (include_cancelled or ev.status != "cancelled")
        ]
        results.sort(key=lambda e: e.start_at)
        return results

    async def get_by_id_for_user(
        self,
        event_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CalendarEventRecord:
        from app.core.authorization import enforce_resource_ownership
        from app.core.exceptions import NotFoundError

        item = self.items.get(event_id)
        if item is None:
            raise NotFoundError("Calendar event not found")
        enforce_resource_ownership(item.owner_id, user, resource_name="calendar_event")
        return item.model_copy(deep=True)

    async def create_for_user(
        self,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CalendarEventRecord:
        now = datetime.now(UTC).isoformat()
        rec = CalendarEventRecord(
            id=uuid4(),
            owner_id=user.user_id,
            external_event_id=payload.get("external_event_id"),
            commitment_id=(
                UUID(str(payload["commitment_id"])) if payload.get("commitment_id") else None
            ),
            title=payload["title"],
            description=payload.get("description"),
            start_at=payload["start_at"],
            end_at=payload["end_at"],
            timezone=payload.get("timezone", "Asia/Kolkata"),
            meeting_link=payload.get("meeting_link"),
            source=payload.get("source", "jarvis"),
            status=payload.get("status", "confirmed"),
            has_conflict=bool(payload.get("has_conflict", False)),
            created_at=now,
            updated_at=now,
        )
        self.items[rec.id] = rec
        return rec.model_copy(deep=True)

    async def update_for_user(
        self,
        event_id: UUID,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CalendarEventRecord:
        existing = await self.get_by_id_for_user(event_id, user, user_jwt)
        patch = dict(payload)
        if "commitment_id" in patch and patch["commitment_id"] is not None:
            patch["commitment_id"] = UUID(str(patch["commitment_id"]))
        updated = existing.model_copy(
            update={**patch, "updated_at": datetime.now(UTC).isoformat()}
        )
        self.items[event_id] = updated
        return updated.model_copy(deep=True)

    async def delete_for_user(
        self,
        event_id: UUID,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> None:
        await self.get_by_id_for_user(event_id, user, user_jwt)
        self.items.pop(event_id, None)

    async def upsert_google_event_for_user(
        self,
        external_event_id: str,
        payload: dict[str, Any],
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> CalendarEventRecord:
        for ev in self.items.values():
            if ev.owner_id == user.user_id and ev.external_event_id == external_event_id:
                return await self.update_for_user(ev.id, payload, user, user_jwt)
        return await self.create_for_user(
            {"external_event_id": external_event_id, **payload}, user, user_jwt
        )


class MockGoogleOAuthClient:
    def __init__(self) -> None:
        self.is_configured = True
        self.revoke_refresh = False

    def resolve_redirect_uri(self, fallback_base_url: str = "") -> str:
        return "http://localhost:8000/api/v1/oauth/google/callback"

    def build_authorization_url(self, state: str, redirect_uri: str) -> str:
        return f"https://accounts.google.com/o/oauth2/v2/auth?state={state}&redirect_uri={redirect_uri}"

    async def exchange_code(self, code: str, redirect_uri: str) -> dict[str, Any]:
        return {
            "access_token": "google-access-1",
            "refresh_token": "google-refresh-1",
            "expires_in": 3600,
            "scope": "https://www.googleapis.com/auth/calendar",
        }

    async def refresh_access_token(self, refresh_token: str) -> dict[str, Any]:
        if self.revoke_refresh:
            raise GoogleOAuthRevokedError("invalid_grant")
        return {"access_token": "google-access-refreshed", "expires_in": 3600}

    async def fetch_userinfo(self, access_token: str) -> dict[str, Any]:
        return {"email": "jarvis.user@gmail.com"}


class MockGoogleCalendarClient:
    def __init__(self) -> None:
        self.fail_first_with_401 = False
        self.created: list[dict[str, Any]] = []
        self.updated: list[str] = []
        self.deleted: list[str] = []
        self.remote_events: list[dict[str, Any]] = [
            {
                "id": "g-evt-sync-1",
                "summary": "Team Standup",
                "start": {"dateTime": "2026-12-21T10:00:00+05:30", "timeZone": "Asia/Kolkata"},
                "end": {"dateTime": "2026-12-21T10:30:00+05:30", "timeZone": "Asia/Kolkata"},
                "hangoutLink": "https://meet.google.com/abc-defg-hij",
                "status": "confirmed",
            }
        ]

    async def list_events(
        self, access_token: str, *, time_min: str, time_max: str, max_results: int = 50
    ) -> list[dict[str, Any]]:
        if self.fail_first_with_401:
            self.fail_first_with_401 = False
            raise GoogleTokenExpiredError("expired")
        return list(self.remote_events)

    async def create_event(
        self,
        access_token: str,
        *,
        summary: str,
        description: str | None,
        start_at: str,
        end_at: str,
        timezone: str,
    ) -> dict[str, Any]:
        if self.fail_first_with_401:
            self.fail_first_with_401 = False
            raise GoogleTokenExpiredError("expired")
        ext_id = f"g-evt-{len(self.created) + 1}"
        self.created.append({"id": ext_id, "summary": summary, "token": access_token})
        return {"id": ext_id, "hangoutLink": "https://meet.google.com/new-meet"}

    async def update_event(
        self, access_token: str, external_event_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.updated.append(external_event_id)
        return {"id": external_event_id, **payload}

    async def delete_event(self, access_token: str, external_event_id: str) -> None:
        self.deleted.append(external_event_id)


def _setup_test_app() -> tuple[
    TestClient,
    list[AuthenticatedUser],
    InMemoryCommitmentRepository,
    InMemoryOAuthConnectionRepository,
    InMemoryCalendarEventRepository,
    MockGoogleOAuthClient,
    MockGoogleCalendarClient,
]:
    settings = Settings(
        environment="test",
        google_client_id="client-id",
        google_client_secret="client-secret",  # noqa: S106
        token_encryption_key="test-encryption-secret",  # noqa: S106
        app_url="http://localhost:5173",
    )
    app = create_app(settings)
    app.state.replay_store = InMemoryReplayStore()
    encryptor = AesGcmTokenEncryptor("test-encryption-secret")
    oauth_repo = InMemoryOAuthConnectionRepository(encryptor)
    cal_repo = InMemoryCalendarEventRepository()
    commit_repo = InMemoryCommitmentRepository()
    oauth_client = MockGoogleOAuthClient()
    cal_client = MockGoogleCalendarClient()

    user_a = AuthenticatedUser(user_id=uuid4(), email="a@example.com", role="authenticated")
    active_user = [user_a]

    app.dependency_overrides[get_current_user] = lambda: active_user[0]
    app.dependency_overrides[get_raw_bearer_token] = lambda: "test-jwt"
    app.dependency_overrides[get_commitment_repository] = lambda: commit_repo
    app.dependency_overrides[get_oauth_connection_repository] = lambda: oauth_repo
    app.dependency_overrides[get_calendar_event_repository] = lambda: cal_repo
    app.dependency_overrides[get_google_oauth_client] = lambda: oauth_client
    app.dependency_overrides[get_google_calendar_client] = lambda: cal_client

    return (
        TestClient(app),
        active_user,
        commit_repo,
        oauth_repo,
        cal_repo,
        oauth_client,
        cal_client,
    )


def test_calendar_and_oauth_require_authentication() -> None:
    app = create_app()
    client = TestClient(app)

    assert client.get("/api/v1/oauth/google/start").status_code == 401
    assert client.get("/api/v1/oauth/google/status").status_code == 401
    assert client.delete("/api/v1/oauth/google").status_code == 401
    assert client.get("/api/v1/calendar/events").status_code == 401
    assert client.post("/api/v1/calendar/events", json={}).status_code == 401
    assert client.post("/api/v1/calendar/availability", json={}).status_code == 401
    assert client.post("/api/v1/calendar/sync").status_code == 401


def test_google_oauth_flow_encrypted_persistence_and_replay_protection() -> None:
    client, active_user, _, oauth_repo, _, _, _ = _setup_test_app()
    user_id = active_user[0].user_id

    start_resp = client.get("/api/v1/oauth/google/start")
    assert start_resp.status_code == 200
    body = start_resp.json()
    assert body["configured"] is True
    state = parse_qs(urlparse(body["authorization_url"]).query)["state"][0]

    cb_resp = client.get(
        "/api/v1/oauth/google/callback",
        params={"code": "auth-code-123", "state": state},
        follow_redirects=False,
    )
    assert cb_resp.status_code == 302
    assert cb_resp.headers["location"] == "http://localhost:5173?oauth=google_connected"

    # Tokens stored encrypted, never plaintext
    raw = oauth_repo.raw_rows[user_id]
    assert raw["access_token_encrypted"] != "google-access-1"  # noqa: S105
    assert raw["refresh_token_encrypted"] != "google-refresh-1"  # noqa: S105

    # Replaying the exact same state must be rejected
    replay_resp = client.get(
        "/api/v1/oauth/google/callback",
        params={"code": "auth-code-123", "state": state},
        follow_redirects=False,
    )
    assert replay_resp.status_code == 302
    assert "oauth_error=invalid_state" in replay_resp.headers["location"]

    status_resp = client.get("/api/v1/oauth/google/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["connected"] is True
    assert status_resp.json()["account_label"] == "jarvis.user@gmail.com"


def test_calendar_crud_conflicts_suggestions_and_commitment_link() -> None:
    client, active_user, _, _, _, _, cal_client = _setup_test_app()

    # Connect Google OAuth first
    start_resp = client.get("/api/v1/oauth/google/start")
    state = parse_qs(urlparse(start_resp.json()["authorization_url"]).query)["state"][0]
    client.get(
        "/api/v1/oauth/google/callback",
        params={"code": "auth-code-123", "state": state},
        follow_redirects=False,
    )

    # Create a personal commitment first (no duplicate commitment should be created)
    task_resp = client.post("/api/v1/tasks", json={"title": "Demo Prep"})
    assert task_resp.status_code == 201
    commitment_id = task_resp.json()["id"]

    # Create calendar event with naive datetimes (defaults to Asia/Kolkata)
    evt_resp = client.post(
        "/api/v1/calendar/events",
        json={
            "title": "Demo Prep Block",
            "start_at": "2026-12-21T14:00:00",
            "end_at": "2026-12-21T15:00:00",
            "commitment_id": commitment_id,
        },
    )
    assert evt_resp.status_code == 201
    evt = evt_resp.json()
    assert evt["timezone"] == "Asia/Kolkata"
    assert "+05:30" in evt["start_at"]
    assert evt["commitment_id"] == commitment_id
    assert evt["source"] == "google_calendar"
    assert evt["external_event_id"] == "g-evt-1"
    assert len(client.get("/api/v1/tasks").json()) == 1

    # Check availability for an overlapping slot -> conflict + alternative suggestions
    avail_resp = client.post(
        "/api/v1/calendar/availability",
        json={
            "start_at": "2026-12-21T14:30:00+05:30",
            "end_at": "2026-12-21T15:30:00+05:30",
            "max_suggestions": 2,
        },
    )
    assert avail_resp.status_code == 200
    avail = avail_resp.json()
    assert avail["available"] is False
    assert avail["has_conflict"] is True
    assert len(avail["conflicts"]) == 1
    assert len(avail["suggested_slots"]) == 2
    assert avail["suggested_slots"][0]["timezone"] == "Asia/Kolkata"

    # Reschedule to conflict-free slot
    resched_resp = client.post(
        f"/api/v1/calendar/events/{evt['id']}/reschedule",
        json={
            "start_at": "2026-12-21T16:00:00+05:30",
            "end_at": "2026-12-21T17:00:00+05:30",
        },
    )
    assert resched_resp.status_code == 200
    assert resched_resp.json()["has_conflict"] is False
    assert "g-evt-1" in cal_client.updated

    # Delete event
    del_resp = client.delete(f"/api/v1/calendar/events/{evt['id']}")
    assert del_resp.status_code == 204
    assert "g-evt-1" in cal_client.deleted


def test_token_refresh_on_401_revoked_handling_and_sync_dedup() -> None:
    client, active_user, _, oauth_repo, _, oauth_client, cal_client = _setup_test_app()
    user_id = active_user[0].user_id

    # Seed expired token
    past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    client.get("/api/v1/oauth/google/start")
    start_resp = client.get("/api/v1/oauth/google/start")
    state = parse_qs(urlparse(start_resp.json()["authorization_url"]).query)["state"][0]
    client.get(
        "/api/v1/oauth/google/callback",
        params={"code": "code", "state": state},
        follow_redirects=False,
    )
    oauth_repo.raw_rows[user_id]["expires_at"] = past
    cal_client.fail_first_with_401 = True

    # Sync twice -> refreshes token and deduplicates external_event_id
    sync1 = client.post("/api/v1/calendar/sync")
    assert sync1.status_code == 200
    assert sync1.json()["synced"] == 1
    sync2 = client.post("/api/v1/calendar/sync")
    assert sync2.status_code == 200
    assert len(client.get("/api/v1/calendar/events").json()) == 1

    # Revoked refresh token -> marks disconnected and returns 401
    oauth_repo.raw_rows[user_id]["expires_at"] = past
    oauth_client.revoke_refresh = True
    revoked_resp = client.post("/api/v1/calendar/sync")
    assert revoked_resp.status_code == 401
    assert oauth_repo.statuses[user_id]["connected"] is False


def test_cross_user_calendar_access_denied() -> None:
    client, active_user, _, _, _, _, _ = _setup_test_app()
    user_a = active_user[0]
    user_b = AuthenticatedUser(user_id=uuid4(), email="b@example.com", role="authenticated")

    create_resp = client.post(
        "/api/v1/calendar/events",
        json={
            "title": "Private Meeting",
            "start_at": "2026-12-22T10:00:00+05:30",
            "end_at": "2026-12-22T11:00:00+05:30",
            "sync_to_google": False,
        },
    )
    assert create_resp.status_code == 201
    event_id = create_resp.json()["id"]

    active_user[0] = user_b
    assert client.get("/api/v1/calendar/events").json() == []
    assert client.get(f"/api/v1/calendar/events/{event_id}").status_code == 403
    assert (
        client.patch(
            f"/api/v1/calendar/events/{event_id}", json={"title": "Hijacked"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/calendar/events/{event_id}/reschedule",
            json={
                "start_at": "2026-12-22T12:00:00+05:30",
                "end_at": "2026-12-22T13:00:00+05:30",
            },
        ).status_code
        == 403
    )
    assert client.delete(f"/api/v1/calendar/events/{event_id}").status_code == 403
    active_user[0] = user_a
