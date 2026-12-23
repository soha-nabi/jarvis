# JARVIS — Support & Resolution Intelligence

A WhatsApp-first assistant with an operations dashboard. A customer writes on
WhatsApp; JARVIS understands the message, does the real work (tasks, memory, web
search, calendar, email) against a Postgres database, and the dashboard shows the
same state the chat changed.

Live demo: https://jarvis-sigma-six-48.vercel.app/

Built for Kipps.AI Hackathon Season 2, Track 02 (Support).

## How Kipps is used

Three entry points, all server-side and authenticated:

| Path | Purpose |
| --- | --- |
| `POST /api/v1/webhooks/kipps/inbound` | The Kipps WhatsApp agent posts a customer message here (`x-kipps-secret`). JARVIS resolves the sender's linked account from `whatsapp_links`, routes the message through the orchestrator, and returns the reply for the agent to send. |
| `POST /api/v1/jarvis/action` | The n8n workflow *JARVIS - Master Action Engine* posts one named action here (`X-Jarvis-Key`). Contract: [docs/N8N_ACTION_CONTRACT.md](docs/N8N_ACTION_CONTRACT.md). |
| `POST /api/v1/kipps/crm/sync` | Contact, tag, custom-field and stage sync back to Kipps, plus optional voice fallback. |

Account linking: the user signs in, generates a 6-digit code in the dashboard,
and sends `LINK 123456` from WhatsApp once. That binds the phone to the account
so every later WhatsApp message acts on the right data.

## What runs today

* **Chat**: dashboard chat → FastAPI → Gemini plan → typed tool → Postgres → answer
  rendered in the UI, with the conversation restored after a refresh.
* **Tasks, memory, agenda, calendar, email drafts, web search**: real rows in
  Supabase, approval required before anything is sent.
* **n8n actions**: ten named actions, aliases, and explicit error statuses
  (`google_not_connected`, `owner_not_linked`, `unsupported_action`, ...).

## Run it locally

Backend (Python 3.12):

```bash
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env        # fill in the values below
uvicorn app.main:app --reload --port 8000
```

Frontend:

```bash
cp .env.example .env        # VITE_SUPABASE_URL, VITE_SUPABASE_PUBLISHABLE_KEY, VITE_API_BASE_URL
npm install
npm run dev
```

Environment the dashboard chat needs:

| Variable | Where | Why |
| --- | --- | --- |
| `VITE_API_BASE_URL` | frontend | the backend URL; without it the chat shows a configuration error instead of pretending |
| `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY` | frontend | sign-in and the dashboard's own reads |
| `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET` | backend | auth verification and data access |
| `GEMINI_API_KEY` | backend | real planning; without it a deterministic rule-based planner answers |
| `TAVILY_API_KEY` or `LINKUP_API_KEY` | backend | live web search |
| `TOKEN_ENCRYPTION_KEY` | backend | encrypting Google tokens at rest |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` | backend | connecting Calendar and Gmail |
| `JARVIS_ACTION_KEY` | backend | the `X-Jarvis-Key` value the n8n workflow sends |
| `KIPPS_API_KEY`, `KIPPS_WORKFLOW_WEBHOOK_URL`, `KIPPS_WEBHOOK_SECRET` | backend | Kipps CRM sync and inbound WhatsApp |

Apply the migrations in `supabase/migrations/` before the first run.

`GET /api/v1/diagnostics` (authenticated) reports exactly what is configured and
which tables exist; the dashboard shows the same list as a banner.

## Prove it works without any credentials

`backend/scripts/local_e2e/` starts a stub that speaks Supabase auth/REST, Gemini
and Tavily, then runs the real backend and the real UI against it.

```bash
python backend/scripts/local_e2e/run_e2e.py   # 28 backend checks, incl. restart persistence
python backend/scripts/local_e2e/ui_e2e.py    # real Chrome: signup -> prompt -> answer -> reload
```

`run_e2e.py` proves: a prompt reaches FastAPI, gets planned, runs a tool, writes
rows, and the conversation is still there after the backend restarts. It also
exercises every n8n action, the unsupported fallback, a wrong key and an
unlinked number. `ui_e2e.py` proves the same path through the dashboard, and
that a page refresh keeps both the task and the transcript. Screenshots land in
`/downloads`.

## Tests

```bash
cd backend && pytest        # unit + integration, no network
npm run typecheck && npm run lint && npm run build
```

## Layout

```
backend/app/
  agents/          orchestrator (plan -> execute -> persist), tool registry, approval policy
  api/v1/          tasks, memory, calendar, email, web, agent, kipps, automation, diagnostics, jarvis actions
  integrations/    supabase, gemini, google calendar, gmail, tavily/linkup, kipps, n8n
  repositories/    RLS-scoped PostgREST access
  services/        business logic per engine
supabase/migrations/   schema, RLS, memory, agent sessions
src/                   dashboard (Vite + React), chat panel, Supabase client
```
