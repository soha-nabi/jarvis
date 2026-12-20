"""Runtime wiring report for the dashboard.

The dashboard used to discover missing configuration by failing silently: an
empty chat, a fallback reply, a table that does not exist. This endpoint reports
what the backend can actually do right now, so the UI can say it out loud.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.config import Settings
from app.core.dependencies import get_app_settings, get_supabase_client
from app.core.security import AuthenticatedUser, get_current_user, get_raw_bearer_token
from app.integrations.supabase_client import SupabaseClient

diagnostics_router = APIRouter(prefix="/diagnostics", tags=["Diagnostics"])

REQUIRED_TABLES: tuple[str, ...] = (
    "personal_commitments",
    "personal_goals",
    "personal_activity",
    "personal_notes",
    "whatsapp_links",
    "kipps_contacts",
    "scheduled_followups",
    "approval_requests",
    "opportunities",
    "calendar_events",
    "email_drafts",
    "integration_status",
    "oauth_connections",
    "agent_sessions",
    "agent_executions",
)

# Tables the schema deliberately locks to the service role. Probing them with
# the caller's user JWT returns 403 by design, so they are probed with the
# service role (or reported as unverified when no service role key is set).
SERVER_ONLY_TABLES: frozenset[str] = frozenset({"oauth_connections"})

MIGRATIONS_BY_TABLE: dict[str, str] = {
    "personal_commitments": "20261218123748_create_personal_intelligence_data.sql",
    "personal_goals": "20261218123748_create_personal_intelligence_data.sql",
    "personal_activity": "20261218123748_create_personal_intelligence_data.sql",
    "personal_notes": "20261218123808_create_personal_notes.sql",
    "whatsapp_links": "20261219123000_jarvis_hackathon_architecture.sql",
    "kipps_contacts": "20261219123000_jarvis_hackathon_architecture.sql",
    "scheduled_followups": "20261219123000_jarvis_hackathon_architecture.sql",
    "approval_requests": "20261219123000_jarvis_hackathon_architecture.sql",
    "opportunities": "20261219123000_jarvis_hackathon_architecture.sql",
    "calendar_events": "20261219123000_jarvis_hackathon_architecture.sql",
    "email_drafts": "20261219123000_jarvis_hackathon_architecture.sql",
    "integration_status": "20261219123000_jarvis_hackathon_architecture.sql",
    "oauth_connections": "20261219123000_jarvis_hackathon_architecture.sql",
    "agent_sessions": "20261220140000_agent_sessions_and_executions.sql",
    "agent_executions": "20261220140000_agent_sessions_and_executions.sql",
}


class TableStatus(BaseModel):
    table: str
    state: Literal["ok", "missing", "error", "server_only"]
    detail: str | None = None


class DiagnosticsResponse(BaseModel):
    backend: Literal["ok"] = "ok"
    environment: str
    supabase_configured: bool
    chat_planner: Literal["gemini", "rule_based"]
    gemini_model: str
    web_search_provider: Literal["tavily", "linkup", "none"]
    google_oauth_configured: bool
    kipps_configured: bool
    cors_origins: list[str]
    cors_origin_regex: str | None
    tables: list[TableStatus]
    blocking_issues: list[str]
    warnings: list[str]
    ready: bool


async def _probe_table(
    client: SupabaseClient,
    table: str,
    user_jwt: str,
    *,
    use_service_role: bool = False,
) -> TableStatus:
    try:
        resp = await client.request(
            "GET",
            f"/rest/v1/{table}",
            user_jwt=None if use_service_role else user_jwt,
            use_service_role=use_service_role,
            params={"select": "id", "limit": "1"},
        )
    except Exception as exc:  # noqa: BLE001 - probe must never raise
        return TableStatus(table=table, state="error", detail=type(exc).__name__)

    if resp.status_code in (200, 206):
        return TableStatus(table=table, state="ok")
    if resp.status_code == 404:
        return TableStatus(table=table, state="missing", detail="table not found")
    detail = ""
    try:
        body = resp.json()
        detail = str(body.get("message") or body.get("hint") or "")
    except ValueError:
        detail = resp.text[:200]
    return TableStatus(
        table=table, state="error", detail=f"HTTP {resp.status_code}: {detail}".strip()
    )


@diagnostics_router.get("", response_model=DiagnosticsResponse)
async def get_diagnostics(
    settings: Annotated[Settings, Depends(get_app_settings)],
    client: Annotated[SupabaseClient, Depends(get_supabase_client)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    user_jwt: Annotated[str, Depends(get_raw_bearer_token)],
) -> DiagnosticsResponse:
    """Report which integrations are configured and which tables exist."""
    tables: list[TableStatus] = []
    if client.is_configured:
        for table in REQUIRED_TABLES:
            if table in SERVER_ONLY_TABLES:
                if not client.has_service_role:
                    tables.append(
                        TableStatus(
                            table=table,
                            state="server_only",
                            detail=(
                                "server-only table; set SUPABASE_SERVICE_ROLE_KEY to probe it"
                            ),
                        )
                    )
                    continue
                tables.append(await _probe_table(client, table, user_jwt, use_service_role=True))
                continue
            tables.append(await _probe_table(client, table, user_jwt))

    blocking: list[str] = []
    warnings: list[str] = []

    if not client.is_configured:
        blocking.append(
            "SUPABASE_URL / SUPABASE_ANON_KEY are not set on the backend, so no data can be read "
            "or written."
        )
    for status in tables:
        if status.state == "missing":
            migration = MIGRATIONS_BY_TABLE.get(status.table, "the schema migrations")
            blocking.append(f"Table '{status.table}' is missing. Apply {migration} in Supabase.")
        elif status.state == "error":
            blocking.append(f"Table '{status.table}' probe failed: {status.detail}")
        elif status.state == "server_only":
            warnings.append(
                f"Table '{status.table}' is server-only and was not probed "
                "(no SUPABASE_SERVICE_ROLE_KEY)."
            )

    gemini_configured = settings.has_secret(settings.gemini_api_key)
    if not gemini_configured:
        warnings.append(
            "GEMINI_API_KEY is not set. Chat still works, but the planner falls back to the "
            "deterministic rule-based intent classifier."
        )

    web_provider: Literal["tavily", "linkup", "none"] = "none"
    if settings.has_secret(settings.tavily_api_key):
        web_provider = "tavily"
    elif settings.has_secret(settings.linkup_api_key):
        web_provider = "linkup"
    else:
        warnings.append(
            "No TAVILY_API_KEY or LINKUP_API_KEY set, so live web search is unavailable."
        )

    google_configured = bool(
        settings.google_client_id and settings.has_secret(settings.google_client_secret)
    )
    if not google_configured:
        warnings.append(
            "GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET are not set, so Calendar and Gmail cannot "
            "be connected."
        )

    kipps_configured = settings.has_secret(settings.kipps_api_key) and bool(
        settings.kipps_workflow_webhook_url
    )
    if not kipps_configured:
        warnings.append(
            "KIPPS_API_KEY / KIPPS_WORKFLOW_WEBHOOK_URL are not set, so CRM sync and WhatsApp "
            "templates stay disabled."
        )

    return DiagnosticsResponse(
        environment=settings.environment,
        supabase_configured=client.is_configured,
        chat_planner="gemini" if gemini_configured else "rule_based",
        gemini_model=settings.gemini_model,
        web_search_provider=web_provider,
        google_oauth_configured=google_configured,
        kipps_configured=kipps_configured,
        cors_origins=settings.cors_origins,
        cors_origin_regex=settings.cors_origin_regex or None,
        tables=tables,
        blocking_issues=blocking,
        warnings=warnings,
        ready=not blocking,
    )
