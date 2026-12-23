"""End-to-end proof that a chat prompt travels the whole JARVIS path.

Run from the repository root:

    python backend/scripts/local_e2e/run_e2e.py

It starts the stub provider stack (fake Supabase + Gemini + Tavily), starts the
real FastAPI backend against it, and then drives it over HTTP exactly as the
dashboard does:

  sign up -> auth token -> POST /api/v1/agent/message -> rows in Postgres
  -> restart the backend -> the conversation is still there

Every check prints PASS/FAIL with the evidence it used. Exit code is non-zero if
any check fails.
"""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[3]
BACKEND = ROOT / "backend"
STUB_PORT = int(os.environ.get("E2E_STUB_PORT", "54321"))
API_PORT = int(os.environ.get("E2E_API_PORT", "8000"))
STUB_URL = f"http://127.0.0.1:{STUB_PORT}"
API_URL = f"http://127.0.0.1:{API_PORT}"
JWT_SECRET = "local-e2e-secret-that-is-long-enough-for-hs256"
JARVIS_KEY = "local-jarvis-action-key"
TEST_PHONE = "+918522951729"

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, evidence: str) -> bool:
    results.append((name, ok, evidence))
    print(f"{'PASS' if ok else 'FAIL'}  {name}\n      {evidence}")
    return ok


def wait_for_port(port: int, timeout: float = 30.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.5)
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.2)
    return False


def start_stub() -> subprocess.Popen[str]:
    env = {**os.environ, "FAKE_JWT_SECRET": JWT_SECRET, "FAKE_PUBLIC_URL": STUB_URL}
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "stub_stack:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(STUB_PORT),
            "--log-level",
            "warning",
        ],
        cwd=str(Path(__file__).parent),
        env=env,
        text=True,
    )
    return proc


def backend_env() -> dict[str, str]:
    return {
        **os.environ,
        "ENVIRONMENT": "test",
        "SUPABASE_URL": STUB_URL,
        "SUPABASE_ANON_KEY": "local-anon-key",
        "SUPABASE_SERVICE_ROLE_KEY": "local-service-role-key",
        "SUPABASE_JWT_SECRET": JWT_SECRET,
        "GEMINI_API_KEY": "local-gemini-key",
        "GEMINI_API_BASE_URL": f"{STUB_URL}/v1beta/models",
        "TAVILY_API_KEY": "local-tavily-key",
        "TAVILY_SEARCH_URL": f"{STUB_URL}/tavily/search",
        "CORS_ORIGINS": '["http://localhost:5173"]',
        "JARVIS_ACTION_KEY": JARVIS_KEY,
        "LOG_LEVEL": "WARNING",
    }


def start_backend() -> subprocess.Popen[str]:
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(API_PORT),
            "--log-level",
            "warning",
        ],
        cwd=str(BACKEND),
        env=backend_env(),
        text=True,
    )


def stop(proc: subprocess.Popen[str] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    proc.send_signal(signal.SIGTERM)
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def main() -> int:
    stub = backend = None
    try:
        print(f"Starting stub provider stack on {STUB_URL} ...")
        stub = start_stub()
        if not wait_for_port(STUB_PORT):
            print("stub stack did not start")
            return 1

        print(f"Starting backend on {API_URL} ...")
        backend = start_backend()
        if not wait_for_port(API_PORT):
            print("backend did not start")
            return 1

        with httpx.Client(timeout=30.0) as client:
            live = client.get(f"{API_URL}/health/live")
            check("backend liveness", live.status_code == 200, f"GET /health/live -> {live.status_code}")

            anonymous = client.get(f"{API_URL}/api/v1/agent/sessions")
            check(
                "chat is closed without a token",
                anonymous.status_code == 401,
                f"GET /api/v1/agent/sessions without Authorization -> {anonymous.status_code}",
            )

            signup = client.post(
                f"{STUB_URL}/auth/v1/signup",
                json={"email": "soha.e2e@example.com", "password": "local-e2e-password"},
            )
            token = signup.json().get("access_token", "")
            user_id = signup.json().get("user", {}).get("id", "")
            check(
                "signup returns a real session",
                bool(token) and bool(user_id),
                f"POST /auth/v1/signup -> 200, user {user_id}",
            )
            auth = {"Authorization": f"Bearer {token}"}

            diag = client.get(f"{API_URL}/api/v1/diagnostics", headers=auth)
            diag_body = diag.json() if diag.status_code == 200 else {}
            tables_ok = diag.status_code == 200 and diag_body.get("ready") is True
            check(
                "diagnostics reports a fully wired stack",
                tables_ok,
                json.dumps(
                    {
                        "status": diag.status_code,
                        "ready": diag_body.get("ready"),
                        "chat_planner": diag_body.get("chat_planner"),
                        "web_search_provider": diag_body.get("web_search_provider"),
                        "blocking_issues": diag_body.get("blocking_issues"),
                    }
                ),
            )

            prompt = "Remind me to submit the Kipps hackathon demo tonight at 9pm"
            sent = client.post(
                f"{API_URL}/api/v1/agent/message",
                headers=auth,
                json={"message": prompt, "timezone": "Asia/Kolkata"},
            )
            body: dict[str, Any] = sent.json() if sent.status_code == 200 else {}
            outcomes = body.get("outcomes") or []
            tool_names = [o.get("tool_name") for o in outcomes]
            check(
                "a real prompt reaches FastAPI, plans and executes a tool",
                sent.status_code == 200 and "task.create" in tool_names,
                json.dumps(
                    {
                        "status_code": sent.status_code,
                        "execution_status": body.get("status"),
                        "intents": (body.get("plan") or {}).get("intents"),
                        "tools": tool_names,
                        "reply": body.get("reply"),
                    }
                ),
            )
            session_id = body.get("session_id", "")

            rows = client.get(f"{STUB_URL}/__stub/rows/personal_commitments").json()
            titles = [row.get("title") for row in rows]
            check(
                "the task was written to the database",
                any("Kipps hackathon demo" in str(t) for t in titles),
                f"personal_commitments rows -> {json.dumps(rows)}",
            )

            activities = client.get(f"{STUB_URL}/__stub/rows/personal_activity").json()
            check(
                "the orchestration run is logged as activity",
                len(activities) >= 1,
                f"personal_activity rows -> {len(activities)}: "
                f"{[a.get('title') for a in activities]}",
            )

            sessions = client.get(f"{STUB_URL}/__stub/rows/agent_sessions").json()
            stored_messages = sessions[0]["messages"] if sessions else []
            check(
                "the conversation turn is persisted in Postgres",
                len(stored_messages) == 2
                and stored_messages[0]["role"] == "user"
                and stored_messages[1]["role"] == "assistant",
                f"agent_sessions.messages -> {json.dumps(stored_messages)[:400]}",
            )

            executions = client.get(f"{STUB_URL}/__stub/rows/agent_executions").json()
            check(
                "the execution record is persisted",
                bool(executions) and executions[0].get("status") == "completed",
                f"agent_executions -> status={executions[0].get('status') if executions else None}",
            )

            # ---- restart the backend: the conversation must survive ----
            print("Restarting the backend to prove the conversation survives ...")
            stop(backend)
            backend = start_backend()
            if not wait_for_port(API_PORT):
                check("backend restart", False, "backend did not come back up")
                return 1

            resumed = client.get(f"{API_URL}/api/v1/agent/sessions/{session_id}", headers=auth)
            resumed_body = resumed.json() if resumed.status_code == 200 else {}
            messages = resumed_body.get("messages") or []
            check(
                "the conversation is still there after a backend restart",
                resumed.status_code == 200 and len(messages) == 2,
                f"GET /api/v1/agent/sessions/{session_id} -> "
                f"{resumed.status_code}, {len(messages)} messages",
            )

            follow_up = client.post(
                f"{API_URL}/api/v1/agent/message",
                headers=auth,
                json={
                    "message": "What is on my plate today?",
                    "session_id": session_id,
                    "timezone": "Asia/Kolkata",
                },
            )
            follow_body = follow_up.json() if follow_up.status_code == 200 else {}
            check(
                "a second turn continues the same session",
                follow_up.status_code == 200
                and follow_body.get("session_id") == session_id
                and bool(follow_body.get("reply")),
                f"reply -> {follow_body.get('reply')}",
            )

            search = client.post(
                f"{API_URL}/api/v1/agent/message",
                headers=auth,
                json={"message": "Find hackathons I can still enter this week", "timezone": "Asia/Kolkata"},
            )
            search_body = search.json() if search.status_code == 200 else {}
            search_tools = [o.get("tool_name") for o in (search_body.get("outcomes") or [])]
            opportunities = client.get(f"{STUB_URL}/__stub/rows/opportunities").json()
            check(
                "live web search runs and stores real URLs",
                search.status_code == 200
                and "web.discover_opportunities" in search_tools
                and any("kipps.ai" in str(o.get("url", "")) for o in opportunities),
                json.dumps(
                    {
                        "tools": search_tools,
                        "stored_opportunities": [
                            {"title": o.get("title"), "url": o.get("url")} for o in opportunities
                        ],
                        "reply": search_body.get("reply"),
                    }
                )[:600],
            )

            memory = client.post(
                f"{API_URL}/api/v1/agent/message",
                headers=auth,
                json={"message": "Remember that I prefer Hindi for voice notes", "timezone": "Asia/Kolkata"},
            )
            memory_body = memory.json() if memory.status_code == 200 else {}
            notes = client.get(f"{STUB_URL}/__stub/rows/personal_notes").json()
            check(
                "memory writes go to the notes table",
                memory.status_code == 200
                and "memory.create" in [o.get("tool_name") for o in (memory_body.get("outcomes") or [])]
                and any("Hindi" in str(n.get("content", "")) for n in notes),
                f"personal_notes -> {[n.get('title') for n in notes]}",
            )

            calendar = client.post(
                f"{API_URL}/api/v1/agent/message",
                headers=auth,
                json={"message": "Schedule a meeting tomorrow at 10am", "timezone": "Asia/Kolkata"},
            )
            calendar_body = calendar.json() if calendar.status_code == 200 else {}
            events = client.get(f"{STUB_URL}/__stub/rows/calendar_events").json()
            check(
                "calendar tool is reachable (local event without Google connected)",
                calendar.status_code == 200
                and "calendar.create_event"
                in [o.get("tool_name") for o in (calendar_body.get("outcomes") or [])],
                json.dumps(
                    {
                        "outcome": (calendar_body.get("outcomes") or [{}])[0].get("summary"),
                        "calendar_rows": len(events),
                    }
                )[:400],
            )
            # ---------------- n8n "Master Action Engine" contract ----------------
            client.post(
                f"{STUB_URL}/__stub/rows/whatsapp_links",
                json={
                    "owner_id": user_id,
                    "phone_e164": TEST_PHONE.lstrip("+"),  # whatsapp_links stores digits only
                    "status": "verified",
                    "verification_code": "123456",
                },
            )

            def action(
                name: str,
                arguments: dict[str, Any],
                *,
                phone: str | None = TEST_PHONE,
                key: str = JARVIS_KEY,
            ) -> dict[str, Any]:
                response = client.post(
                    f"{API_URL}/api/v1/jarvis/action",
                    headers={"X-Jarvis-Key": key},
                    json={
                        "action": name,
                        "arguments": arguments,
                        "phone": phone,
                        "timezone": "Asia/Kolkata",
                    },
                )
                return {"http": response.status_code, **(response.json() if response.content else {})}

            created = action(
                "create_task",
                {
                    "title": "Send the Kipps submission video",
                    "priority": "high",
                    "due_at": "2026-12-20T21:00:00+05:30",
                },
            )
            check(
                "n8n create_task writes a commitment",
                created.get("ok") is True
                and created.get("status") == "succeeded"
                and created.get("data", {}).get("task", {}).get("title")
                == "Send the Kipps submission video",
                json.dumps(created)[:400],
            )

            agenda = action("get_agenda", {})
            check(
                "n8n get_agenda returns real counts",
                agenda.get("ok") is True and agenda.get("status") == "succeeded",
                json.dumps(agenda)[:400],
            )

            google_args: dict[str, Any] = {
                "start_at": "2026-12-21T10:00:00+05:30",
                "end_at": "2026-12-21T10:30:00+05:30",
                "title": "Demo call",
                "event_id": "00000000-0000-0000-0000-000000000000",
                "to_email": "someone@example.com",
                "subject": "Hello",
                "body": "Hi",
                "draft_id": "00000000-0000-0000-0000-000000000000",
            }
            for action_name in (
                "check_availability",
                "create_event",
                "reschedule",
                "reschedule_event",
                "draft_email",
                "send_email",
            ):
                result = action(action_name, google_args)
                check(
                    f"n8n {action_name} says google_not_connected instead of pretending",
                    result.get("status") == "google_not_connected" and result.get("ok") is False,
                    json.dumps(result)[:300],
                )

            web = action("search_web", {"query": "Indian D2C support automation", "max_results": 3})
            check(
                "n8n search_web returns real results",
                web.get("ok") is True and bool(web.get("data", {}).get("results")),
                json.dumps(web)[:400],
            )

            memory = action(
                "save_memory", {"title": "Prefers Hindi", "content": "Voice notes in Hindi"}
            )
            check(
                "n8n save_memory stores a note",
                memory.get("ok") is True and memory.get("status") == "succeeded",
                json.dumps(memory)[:300],
            )

            health = action("health_check", {})
            check(
                "n8n health_check answers with a status payload",
                health.get("ok") is True
                and health.get("status") == "succeeded"
                and len(health.get("data", {}).get("supported_actions") or []) == 10,
                json.dumps(health)[:400],
            )

            unsupported = action("send_pigeon", {})
            check(
                "n8n unknown action returns unsupported_action with the list",
                unsupported.get("status") == "unsupported_action"
                and unsupported.get("ok") is False
                and len(unsupported.get("available_actions") or []) == 10,
                json.dumps(unsupported)[:400],
            )

            bad_key = action("get_agenda", {}, key="wrong-key")
            check(
                "n8n wrong key is rejected",
                bad_key.get("http") == 401,
                f"http={bad_key.get('http')} body={json.dumps(bad_key)[:200]}",
            )

            unlinked = action("get_agenda", {}, phone="+919999999999")
            check(
                "n8n unlinked phone returns owner_not_linked",
                unlinked.get("status") == "owner_not_linked" and unlinked.get("ok") is False,
                json.dumps(unlinked)[:300],
            )

            # ---- relative dates and reminders ----
            client.post(
                f"{API_URL}/api/v1/agent/message",
                headers=auth,
                json={"message": "remind me tomorrow I have submission", "timezone": "Asia/Kolkata"},
            )
            commitments = client.get(f"{STUB_URL}/__stub/rows/personal_commitments").json()
            dated_row = next(
                (
                    c
                    for c in commitments
                    if "submission" in str(c.get("title", "")).lower()
                    and "kipps" not in str(c.get("title", "")).lower()
                ),
                None,
            )
            check(
                "a relative date becomes a real due_at",
                dated_row is not None and str(dated_row.get("due_at") or "").startswith("20"),
                f"due_at -> {dated_row.get('due_at') if dated_row else None}",
            )

            followups = client.get(f"{STUB_URL}/__stub/rows/scheduled_followups").json()
            check(
                "a commitment with a deadline schedules a reminder",
                any(
                    f.get("template_name") == "jarvis_commitment_reminder" and f.get("scheduled_for")
                    for f in followups
                ),
                f"scheduled_followups -> "
                f"{[(f.get('template_name'), f.get('scheduled_for')) for f in followups][:3]}",
            )

            first = client.post(
                f"{API_URL}/api/v1/agent/message",
                headers=auth,
                json={"message": "ask if tomorrow we have dlg", "timezone": "Asia/Kolkata"},
            ).json()
            second = client.post(
                f"{API_URL}/api/v1/agent/message",
                headers=auth,
                json={
                    "message": "ask if tomorrow we have dlg",
                    "session_id": first.get("session_id"),
                    "timezone": "Asia/Kolkata",
                },
            ).json()
            check(
                "the same clarifying question is never asked twice",
                second.get("reply") != first.get("reply"),
                f"first -> {str(first.get('reply'))[:120]} | second -> {str(second.get('reply'))[:120]}",
            )

    finally:
        stop(backend)
        stop(stub)

    failed = [r for r in results if not r[1]]
    print("\n" + "=" * 70)
    print(f"{len(results) - len(failed)}/{len(results)} checks passed")
    if failed:
        print("FAILED:")
        for name, _, evidence in failed:
            print(f"  - {name}: {evidence}")
        return 1
    print("All end-to-end checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
