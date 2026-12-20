"""A local stand-in for Supabase, Gemini and Tavily.

Purpose: prove the JARVIS request path works end to end without any real
credentials. The FastAPI backend runs unmodified; it simply points at this
process instead of the real providers:

    SUPABASE_URL=http://127.0.0.1:54321
    GEMINI_API_BASE_URL=http://127.0.0.1:54321/v1beta/models
    TAVILY_SEARCH_URL=http://127.0.0.1:54321/tavily/search

What it emulates:

* GoTrue auth: signup, password grant, refresh, /user, /settings. Tokens are
  HS256 JWTs signed with FAKE_JWT_SECRET and carry the issuer the backend
  expects (`<SUPABASE_URL>/auth/v1`).
* PostgREST: the subset of REST the backend uses - select columns, `eq.`
  filters, order, limit, insert with `Prefer: return=representation`, patch,
  delete - over an in-memory table store. Unknown tables return the same 404
  PostgREST returns (code PGRST205).
* Gemini generateContent: returns a deterministic plan JSON for the planner
  prompt, and a deterministic embedding vector.
* Tavily /search: returns two fixed results with real URLs.

Nothing here is a mock of JARVIS itself. Every row the backend writes is a real
row this process stores, and every response the backend returns was computed by
the backend from those rows.
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from typing import Any
from urllib.parse import parse_qs, urlparse

import jwt
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

JWT_SECRET = os.environ.get("FAKE_JWT_SECRET", "local-e2e-secret-that-is-long-enough-for-hs256")
PUBLIC_URL = os.environ.get("FAKE_PUBLIC_URL", "http://127.0.0.1:54321")
ISSUER = f"{PUBLIC_URL}/auth/v1"

KNOWN_TABLES = (
    "workspaces",
    "conversations",
    "messages",
    "payment_checks",
    "support_cases",
    "audit_events",
    "webhook_events",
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

TABLES: dict[str, list[dict[str, Any]]] = {name: [] for name in KNOWN_TABLES}
USERS: dict[str, dict[str, Any]] = {}  # email -> user row
PASSWORDS: dict[str, str] = {}
SESSIONS: dict[str, str] = {}  # refresh_token -> user id

DEFAULT_COLUMNS = ("id", "created_at", "updated_at", "owner_id")

app = FastAPI(title="JARVIS local e2e stub")
# The real Supabase project answers CORS for the dashboard origin; so does this.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=False,
)


# --------------------------------------------------------------------------- #
# auth
# --------------------------------------------------------------------------- #
def _issue_tokens(user: dict[str, Any]) -> dict[str, Any]:
    now = int(time.time())
    access = jwt.encode(
        {
            "iss": ISSUER,
            "aud": "authenticated",
            "sub": user["id"],
            "email": user["email"],
            "role": "authenticated",
            "aal": "aal1",
            "session_id": str(uuid.uuid4()),
            "iat": now,
            "exp": now + 3600,
        },
        JWT_SECRET,
        algorithm="HS256",
    )
    refresh = str(uuid.uuid4())
    SESSIONS[refresh] = user["id"]
    return {
        "access_token": access,
        "token_type": "bearer",
        "expires_in": 3600,
        "expires_at": now + 3600,
        "refresh_token": refresh,
        "user": user,
    }


def _user_from_bearer(request: Request) -> dict[str, Any] | None:
    header = request.headers.get("authorization") or ""
    if not header.lower().startswith("bearer "):
        return None
    token = header.split(" ", 1)[1].strip()
    try:
        claims = jwt.decode(token, JWT_SECRET, algorithms=["HS256"], audience="authenticated")
    except jwt.PyJWTError:
        return None
    return {"id": claims["sub"], "email": claims.get("email")}


@app.get("/auth/v1/settings")
async def auth_settings() -> dict[str, Any]:
    return {"external": {}, "disable_signup": False, "mailer_autoconfirm": True}


@app.post("/auth/v1/signup")
async def signup(request: Request) -> JSONResponse:
    body = await request.json()
    email = str(body.get("email") or "").strip().lower()
    password = str(body.get("password") or "")
    if not email or not password:
        raise HTTPException(status_code=422, detail="email and password are required")
    user = USERS.get(email)
    if user is None:
        user = {
            "id": str(uuid.uuid4()),
            "email": email,
            "role": "authenticated",
            "aud": "authenticated",
            "app_metadata": {"provider": "email"},
            "user_metadata": {},
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        USERS[email] = user
        PASSWORDS[email] = password
    return JSONResponse({**_issue_tokens(user), "user": user})


@app.post("/auth/v1/token")
async def token(request: Request) -> JSONResponse:
    grant = parse_qs(urlparse(str(request.url)).query).get("grant_type", [""])[0]
    body = await request.json()
    if grant == "refresh_token":
        refresh = str(body.get("refresh_token") or "")
        user_id = SESSIONS.get(refresh)
        if user_id is None:
            raise HTTPException(status_code=400, detail="invalid refresh token")
        user = next(u for u in USERS.values() if u["id"] == user_id)
        return JSONResponse(_issue_tokens(user))

    email = str(body.get("email") or "").strip().lower()
    password = str(body.get("password") or "")
    user = USERS.get(email)
    if user is None or PASSWORDS.get(email) != password:
        return JSONResponse(
            {"error": "invalid_grant", "error_description": "Invalid login credentials"},
            status_code=400,
        )
    return JSONResponse(_issue_tokens(user))


@app.get("/auth/v1/user")
async def get_user(request: Request) -> JSONResponse:
    user = _user_from_bearer(request)
    if user is None:
        return JSONResponse({"message": "invalid claim"}, status_code=401)
    full = next((u for u in USERS.values() if u["id"] == user["id"]), None)
    if full is None:
        return JSONResponse({"message": "user not found"}, status_code=404)
    return JSONResponse(full)


@app.post("/auth/v1/logout")
async def logout() -> Response:
    return Response(status_code=204)


# --------------------------------------------------------------------------- #
# PostgREST subset
# --------------------------------------------------------------------------- #
def _jwt_sub(request: Request) -> str | None:
    """Mimic auth.uid(): the owner of an insert is the token's subject."""
    header = request.headers.get("authorization") or ""
    if not header.lower().startswith("bearer "):
        return None
    try:
        claims = jwt.decode(
            header.split(" ", 1)[1].strip(),
            JWT_SECRET,
            algorithms=["HS256"],
            audience="authenticated",
        )
    except jwt.PyJWTError:
        return None
    return str(claims.get("sub") or "") or None


def _coerce(table: str, row: dict[str, Any]) -> dict[str, Any]:
    """Fill database defaults the real schema would fill."""
    now = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    out = dict(row)
    out.setdefault("id", str(uuid.uuid4()))
    out.setdefault("created_at", now)
    if table != "personal_activity":
        out.setdefault("updated_at", now)
    return out


def _match(row: dict[str, Any], params: dict[str, list[str]]) -> bool:
    for key, values in params.items():
        if key in {"select", "order", "limit", "offset", "on_conflict"}:
            continue
        for value in values:
            if value.startswith("eq."):
                expected = value[3:]
                actual = row.get(key)
                if isinstance(actual, bool):
                    actual = "true" if actual else "false"
                if actual is None or str(actual) != expected:
                    return False
            elif value.startswith("in."):
                options = value[3:].strip("()").split(",")
                if str(row.get(key)) not in options:
                    return False
            elif value == "is.null":
                if row.get(key) is not None:
                    return False
            elif value == "not.is.null":
                if row.get(key) is None:
                    return False
    return True


def _apply_order(rows: list[dict[str, Any]], order: str) -> list[dict[str, Any]]:
    for clause in reversed([c for c in order.split(",") if c.strip()]):
        parts = clause.split(".")
        field = parts[0]
        descending = "desc" in parts[1:]
        nulls_first = "nullsfirst" in parts[1:]
        rows.sort(
            key=lambda r: (r.get(field) is not None) if nulls_first else (r.get(field) is None),
            reverse=descending,
        )
        rows.sort(
            key=lambda r: (r.get(field) if r.get(field) is not None else ""),
            reverse=descending,
        )
    return rows


def _project(row: dict[str, Any], select: str) -> dict[str, Any]:
    if not select or select == "*":
        return dict(row)
    wanted = [c.strip() for c in select.split(",") if c.strip()]
    return {c: row.get(c) for c in wanted if c in row or c in DEFAULT_COLUMNS}


@app.api_route("/rest/v1/{table}", methods=["GET", "POST", "PATCH", "DELETE", "HEAD"])
async def rest(table: str, request: Request) -> Response:
    if table not in TABLES:
        return JSONResponse(
            {
                "code": "PGRST205",
                "details": f"Could not find the table 'public.{table}' in the schema cache",
                "hint": None,
                "message": f"Could not find the table 'public.{table}' in the schema cache",
            },
            status_code=404,
        )

    rows = TABLES[table]
    params = parse_qs(urlparse(str(request.url)).query, keep_blank_values=True)
    select = params.get("select", ["*"])[0]
    prefer = request.headers.get("prefer", "")

    if request.method == "GET":
        matched = [r for r in rows if _match(r, params)]
        if "order" in params:
            matched = _apply_order(matched, params["order"][0])
        limit = int(params.get("limit", ["0"])[0] or 0)
        if limit:
            matched = matched[:limit]
        payload: Any = [_project(r, select) for r in matched]
        if request.headers.get("accept", "").startswith("application/vnd.pgrst.object"):
            if not payload:
                return JSONResponse(
                    {"code": "PGRST116", "message": "JSON object requested, 0 rows returned"},
                    status_code=406,
                )
            payload = payload[0]
        return JSONResponse(payload)

    if request.method == "POST":
        sub = _jwt_sub(request)
        body = await request.json()
        incoming = body if isinstance(body, list) else [body]
        created: list[dict[str, Any]] = []
        for item in incoming:
            if not isinstance(item, dict):
                continue
            row = _coerce(table, item)
            if row.get("owner_id") in (None, "") and sub is not None:
                row["owner_id"] = sub
            if table == "agent_sessions" and any(r["id"] == row["id"] for r in rows):
                return JSONResponse(
                    {"code": "23505", "message": "duplicate key value violates unique constraint"},
                    status_code=409,
                )
            rows.append(row)
            created.append(_project(row, select))
        if "return=representation" in prefer:
            return JSONResponse(created, status_code=201)
        return Response(status_code=201)

    if request.method == "PATCH":
        body = await request.json()
        updated: list[dict[str, Any]] = []
        for row in rows:
            if _match(row, params):
                row.update(body)
                if table != "personal_activity":
                    row.setdefault("updated_at", time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()))
                updated.append(_project(row, select))
        if "return=representation" in prefer:
            return JSONResponse(updated)
        return Response(status_code=204)

    if request.method == "DELETE":
        remaining = [r for r in rows if not _match(r, params)]
        TABLES[table] = remaining
        return Response(status_code=204)

    return Response(status_code=405)


# --------------------------------------------------------------------------- #
# Gemini
# --------------------------------------------------------------------------- #
def _plan_for_prompt(prompt: str) -> dict[str, Any]:
    text = prompt.lower()

    def has(*words: str) -> bool:
        return any(w in text for w in words)

    steps: list[dict[str, Any]] = []
    intents: list[str] = []

    user_message = ""
    match = re.search(r"<user_message>(.*?)</user_message>", prompt, re.S)
    if match:
        user_message = match.group(1).strip()
    lower_message = user_message.lower()

    def message_has(*words: str) -> bool:
        return any(w in lower_message for w in words)

    if message_has("email", "gmail", "inbox", "draft a reply"):
        intents.append("email")
    if message_has("search", "find", "hackathon", "internship", "opportunit"):
        intents.append("web")
        steps.append(
            {
                "tool_name": "web.discover_opportunities",
                "arguments": {"query": user_message[:200], "opportunity_type": "general"},
                "rationale": "Live web search for opportunities",
            }
        )
    if message_has("remember", "memory", "note that", "i prefer"):
        intents.append("memory")
        steps.append(
            {
                "tool_name": "memory.create",
                "arguments": {
                    "title": "Remembered from chat",
                    "content": user_message[:500],
                    "memory_category": "preference" if "prefer" in lower_message else "fact",
                },
                "rationale": "Store a durable memory",
            }
        )
    if message_has("agenda", "what's on my plate", "today"):
        intents.append("daily_agenda")
        steps.append(
            {
                "tool_name": "agenda.daily_summary",
                "arguments": {},
                "rationale": "Daily agenda",
            }
        )
    if message_has("meeting", "schedule", "calendar", "book"):
        intents.append("calendar")
        steps.append(
            {
                "tool_name": "calendar.create_event",
                "arguments": {
                    "title": user_message[:120],
                    "start_at": "2026-12-21T10:00:00+05:30",
                    "end_at": "2026-12-21T10:30:00+05:30",
                    "timezone": "Asia/Kolkata",
                },
                "rationale": "Schedule the requested block",
            }
        )
    if message_has("remind", "todo", "to-do", "task", "submit", "deadline", "promise"):
        intents.append("task")
        steps.append(
            {
                "tool_name": "task.create",
                "arguments": {
                    "title": user_message[:120],
                    "details": "Captured from the dashboard chat",
                    "priority": "high" if message_has("urgent", "important", "tonight") else "normal",
                    "source": "jarvis",
                },
                "rationale": "Create a commitment from the chat message",
            }
        )

    if not steps and not intents:
        intents = ["general"]

    return {
        "intents": intents,
        "needs_clarification": False,
        "clarifying_question": None,
        "steps": steps,
    }


@app.post("/v1beta/models/{model_action:path}")
async def gemini(model_action: str, request: Request) -> JSONResponse:
    body = await request.json()
    if "embedContent" in model_action:
        return JSONResponse({"embedding": {"values": [0.01] * 768}})

    prompt = ""
    for part in (body.get("contents") or [{}])[0].get("parts") or []:
        prompt += str(part.get("text") or "")
    system = ""
    for part in (body.get("systemInstruction") or {}).get("parts") or []:
        system += str(part.get("text") or "")

    if "Web Intelligence" in system:
        payload: dict[str, Any] = {
            "summary": "Two upcoming hackathons were found; deadlines are stated in the sources."
        }
    elif "Opportunity Discovery" in system:
        payload = {
            "summary": "Found one relevant hackathon with a verified link.",
            "opportunities": [
                {
                    "title": "Kipps.AI Hackathon Season 2",
                    "description": "Support automation track, submissions close tonight.",
                    "organizer": "Kipps.AI",
                    "location": "Online",
                    "event_date": "unknown",
                    "registration_deadline": "2026-12-20",
                    "eligibility": "unknown",
                    "registration_link": "https://kipps.ai/hackathon",
                    "source_url": "https://kipps.ai/hackathon",
                    "relevance_score": 0.92,
                }
            ],
        }
    elif "Memory Extractor" in system:
        payload = {"memories": []}
    else:
        payload = _plan_for_prompt(prompt)

    return JSONResponse(
        {
            "candidates": [
                {"content": {"parts": [{"text": json.dumps(payload)}]}, "finishReason": "STOP"}
            ]
        }
    )


# --------------------------------------------------------------------------- #
# Tavily
# --------------------------------------------------------------------------- #
@app.post("/tavily/search")
async def tavily(request: Request) -> JSONResponse:
    body = await request.json()
    query = str(body.get("query") or "")
    return JSONResponse(
        {
            "query": query,
            "results": [
                {
                    "title": "Kipps.AI Hackathon Season 2",
                    "url": "https://kipps.ai/hackathon",
                    "content": "Season 2 submissions close 20 December 2026, 11:59 PM IST.",
                    "score": 0.92,
                },
                {
                    "title": "Support automation track rules",
                    "url": "https://kipps.ai/hackathon/tracks",
                    "content": "Track 02 Support: query resolution, escalation, human handoff.",
                    "score": 0.81,
                },
            ],
        }
    )


@app.post("/__stub/rows/{table}")
async def insert_rows(table: str, request: Request) -> JSONResponse:
    """Test hook: seed a row the way the real database would hold it."""
    body = await request.json()
    rows = TABLES.setdefault(table, [])
    incoming = body if isinstance(body, list) else [body]
    for item in incoming:
        rows.append(_coerce(table, item))
    return JSONResponse({"inserted": len(incoming)})


@app.get("/__stub/rows/{table}")
async def dump_rows(table: str) -> JSONResponse:
    """Test hook: read what the backend actually persisted."""
    return JSONResponse(TABLES.get(table, []))
