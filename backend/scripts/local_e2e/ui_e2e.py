"""Browser test: a real prompt typed into the dashboard, end to end.

Starts the stub provider stack, the real FastAPI backend and the real Vite dev
server, then drives the dashboard in Chrome:

  sign up -> type a prompt -> read the answer in the UI -> reload the page
  -> the task and the conversation are still there

Screenshots land in /downloads so they can be attached as evidence.

    python backend/scripts/local_e2e/ui_e2e.py
"""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
STUB_PORT = 54321
API_PORT = 8000
WEB_PORT = 5173
STUB_URL = f"http://127.0.0.1:{STUB_PORT}"
API_URL = f"http://127.0.0.1:{API_PORT}"
WEB_URL = f"http://127.0.0.1:{WEB_PORT}"
JWT_SECRET = "local-e2e-secret-that-is-long-enough-for-hs256"
SHOTS = Path("/downloads")

PROMPT = "Remind me to submit the Kipps hackathon demo tonight at 9pm"


def wait_for_port(port: int, timeout: float = 60.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.5)
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.25)
    return False


def stop(proc: subprocess.Popen[str] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    proc.send_signal(signal.SIGTERM)
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def main() -> int:
    from playwright.sync_api import sync_playwright

    procs: list[subprocess.Popen[str]] = []
    failures: list[str] = []

    def check(name: str, ok: bool, evidence: str) -> None:
        print(f"{'PASS' if ok else 'FAIL'}  {name}\n      {evidence}")
        if not ok:
            failures.append(name)

    try:
        procs.append(
            subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "stub_stack:app",
                    "--port",
                    str(STUB_PORT),
                    "--log-level",
                    "warning",
                ],
                cwd=str(Path(__file__).parent),
                env={
                    **os.environ,
                    "FAKE_JWT_SECRET": JWT_SECRET,
                    "FAKE_PUBLIC_URL": STUB_URL,
                },
                text=True,
            )
        )
        if not wait_for_port(STUB_PORT):
            print("stub did not start")
            return 1

        procs.append(
            subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--port",
                    str(API_PORT),
                    "--log-level",
                    "warning",
                ],
                cwd=str(ROOT / "backend"),
                env={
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
                    "CORS_ORIGINS": f'["{WEB_URL}"]',
                    "LOG_LEVEL": "WARNING",
                },
                text=True,
            )
        )
        if not wait_for_port(API_PORT):
            print("backend did not start")
            return 1

        procs.append(
            subprocess.Popen(
                ["npm", "run", "dev", "--", "--port", str(WEB_PORT), "--strictPort"],
                cwd=str(ROOT),
                env={
                    **os.environ,
                    "VITE_SUPABASE_URL": STUB_URL,
                    "VITE_SUPABASE_ANON_KEY": "local-anon-key",
                    "VITE_API_BASE_URL": API_URL,
                },
                text=True,
            )
        )
        if not wait_for_port(WEB_PORT, timeout=90):
            print("vite did not start")
            return 1

        SHOTS.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            console_errors: list[str] = []
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)

            page.goto(WEB_URL, wait_until="domcontentloaded", timeout=90000)
            page.get_by_role("button", name="Get started").click()
            page.fill("#email", "soha.ui@example.com")
            page.fill("#password", "local-e2e-password")
            page.get_by_role("button", name="Create workspace").click()

            try:
                page.wait_for_selector("input[aria-label='Message JARVIS']", timeout=20000)
            except Exception:
                SHOTS.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(SHOTS / "jarvis-signup-debug.png"), full_page=True)
                print("DEBUG url:", page.url)
                print("DEBUG body:", page.inner_text("body")[:1200])
                print("DEBUG console:", console_errors[:6])
                raise
            check(
                "signup lands in the dashboard",
                page.is_visible("input[aria-label='Message JARVIS']"),
                f"workspace chat input visible at {page.url}",
            )

            chat = page.locator("input[aria-label='Message JARVIS']")
            chat.fill(PROMPT)
            page.get_by_role("button", name="Send").click()

            page.wait_for_function(
                """() => {
                    const bubbles = Array.from(document.querySelectorAll('.chat-turn-assistant .chat-bubble p'));
                    return bubbles.some((b) => (b.textContent || '').includes('Created commitment'));
                }""",
                timeout=30000,
            )
            reply = page.locator(".chat-turn-assistant .chat-bubble p").last.inner_text()
            check(
                "the prompt gets a real answer rendered in the UI",
                "Created commitment" in reply,
                f"assistant bubble: {reply[:200]}",
            )
            page.screenshot(path=str(SHOTS / "jarvis-chat-answer.png"), full_page=False)

            tool_pills = page.locator(".chat-pill-tool").all_inner_texts()
            check(
                "the tool that ran is shown on the answer",
                any("task.create" in pill for pill in tool_pills),
                f"tool pills: {tool_pills}",
            )

            commitment_titles = page.locator(".commitment-row strong").all_inner_texts()
            check(
                "the new commitment appears on the dashboard immediately",
                any("Kipps hackathon demo" in title for title in commitment_titles),
                f"commitment rows: {commitment_titles[:5]}",
            )

            page.reload(wait_until="domcontentloaded", timeout=90000)
            page.wait_for_selector("input[aria-label='Message JARVIS']", timeout=30000)
            page.wait_for_function(
                """() => document.querySelectorAll('.chat-turn').length >= 2""",
                timeout=30000,
            )
            transcript = page.locator(".chat-turn .chat-bubble p").all_inner_texts()
            check(
                "the conversation survives a page refresh",
                any(PROMPT in text for text in transcript),
                f"turns after reload: {len(transcript)}",
            )

            titles_after = page.locator(".commitment-row strong").all_inner_texts()
            check(
                "the commitment survives a page refresh",
                any("Kipps hackathon demo" in title for title in titles_after),
                f"commitment rows after reload: {titles_after[:5]}",
            )
            page.screenshot(path=str(SHOTS / "jarvis-after-refresh.png"), full_page=False)

            blocking_console = [
                error
                for error in console_errors
                if "realtime" not in error.lower() and "websocket" not in error.lower()
            ]
            check(
                "no unexpected console errors",
                len(blocking_console) == 0,
                f"console errors: {blocking_console[:3]}",
            )

            browser.close()
    finally:
        for proc in reversed(procs):
            stop(proc)

    print("\n" + "=" * 70)
    if failures:
        print(f"{len(failures)} UI check(s) failed: {failures}")
        return 1
    print("All UI checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
