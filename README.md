<div align="center">

<img src="docs/assets/jarvis-readme-banner.svg" alt="JARVIS — Your Agentic WhatsApp Personal Assistant" width="100%" />

<br />

### Your commitments, conversations and actions. One intelligent assistant.

[Open the live demo](https://jarvis-sigma-six-48.vercel.app/) · [Architecture](#architecture) · [KippsAI](#how-we-used-kippsai) · [Setup](#get-started) · [Security](#security)

<br />

[![React](https://img.shields.io/badge/React-18-20232a?logo=react&logoColor=61dafb)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5-3178c6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Python-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Supabase](https://img.shields.io/badge/Supabase-Postgres%20%7C%20Auth-3ecf8e?logo=supabase&logoColor=white)](https://supabase.com/)
[![Kipps.AI](https://img.shields.io/badge/Agent-Kipps.AI-f97316)](https://kipps.ai/)
[![n8n](https://img.shields.io/badge/Automation-n8n-ea4b71?logo=n8n&logoColor=white)](https://n8n.io/)
[![Gemini](https://img.shields.io/badge/LLM-Gemini-4285f4?logo=google&logoColor=white)](https://ai.google.dev/)
[![Vercel](https://img.shields.io/badge/Web-Vercel-000?logo=vercel&logoColor=white)](https://vercel.com/)

</div>

---

## Product

### Live demo

Visit **[jarvis-sigma-six-48.vercel.app](https://jarvis-sigma-six-48.vercel.app/)**. Google, Kipps, n8n and model-backed actions require their corresponding backend configuration and user authorization.

### Workspace showcase

No genuine product screenshots or workflow captures are committed in this repository yet. The image below is an explicit placeholder, not a product screenshot. Replace it with reviewed captures in `docs/assets/screenshots/` when available.

<p align="center">
  <img src="docs/assets/screenshots/screenshot-placeholder.svg" width="760" alt="Screenshot placeholder: no actual product screenshot is available in the repository" />
</p>

| Workspace area | What it supports |
| --- | --- |
| Dashboard | Entry point for the authenticated JARVIS workspace |
| Chat | Agent conversations, saved sessions and action results |
| Tasks | Owner-scoped task creation, listing, completion and updates |
| Calendar | Google Calendar connection and event workflows, when OAuth is configured |
| Opportunities | Public web discovery and saved opportunity records |
| Approvals | Review queue for gated actions, including email sending |

### Demo video

**YouTube demo:** _Add the published video URL here._ This is a placeholder; no video URL is currently included in the repository.

## JARVIS in Action

Experience JARVIS through WhatsApp, with the conversation powered by Kipps.AI. Ask naturally about everyday tasks or opportunity discovery without switching between applications. The examples below show a WhatsApp conversation; provider configuration and account linking are required for live actions.

<div align="center">

| Meet Your Personal AI Assistant | Opportunity Discovery Request |
|:---:|:---:|
| <img src="docs/assets/screenshots/whatsapp-assistant-placeholder.svg" width="300" alt="Placeholder for the WhatsApp assistant introduction screenshot" /> | <img src="docs/assets/screenshots/whatsapp-opportunity-placeholder.svg" width="300" alt="Placeholder for the WhatsApp opportunity discovery screenshot" /> |

</div>

> **Screenshot assets needed:** The two screenshots are visible in the conversation, but their original image files are not available in the repository workspace. These marked placeholders must be replaced with the provided screenshots before presenting them as product captures.

### Behind the Conversation

- Natural language understanding through Kipps.AI
- Context-aware conversational responses
- Custom API functions for supported external actions
- Integration with FastAPI and configured n8n workflows
- Persistent personal workspace through Supabase

## The problem

Personal commitments are spread across chats, email, calendars and notes. Small tasks and follow-ups get lost between the places where people talk and the places where they organize their day. Most assistants can answer a question, but completing an action safely across those tools takes context, permissions and a reliable record of what happened.

## The solution

**JARVIS** brings a conversational assistant and a personal workspace together. A user can ask for help in the authenticated web app or through a linked WhatsApp account. The assistant interprets the request, invokes supported tools, and stores workspace data under the signed-in owner. Destructive and outbound actions pass through explicit approval rules. The workspace brings chat, tasks, calendar, email drafts, opportunities and memory into one place.

The deployed experience and integrations depend on the credentials and provider setup described below. A feature in the codebase is not necessarily enabled in the public demo.

## What JARVIS can do

- Hold authenticated assistant conversations and retain session history.
- Create and manage personal tasks and commitments.
- Connect Google Calendar and Gmail through user OAuth, when configured.
- Draft email and keep sending behind an approval step.
- Search public information and discover opportunities using configured Tavily or Linkup providers.
- Store user memory and retrieve relevant context for agent requests.
- Link a WhatsApp sender to an account with a one-time linking code, then handle inbound messages through the Kipps webhook.
- Synchronize supported contact and CRM updates with Kipps when its API credentials are configured.
- Run scheduled follow-up checks and n8n-triggered actions when those integrations are configured.

These are implemented code paths; provider credentials, database migrations, OAuth consent and external account configuration determine whether each is usable in a particular deployment. The included n8n scheduler JSON is an **inactive template** and is not evidence of a running workflow. Voice-agent UI configuration is documented separately in `docs/KIPPS_VOICE_SETUP.md`; that configuration does not imply transcript ingestion into JARVIS.

### Example use cases

- Turn a WhatsApp request into an owner-scoped task and follow-up.
- Ask what is on the calendar and create an event after checking availability.
- Draft a reply and review it before the assistant sends it.
- Search the public web for opportunities and save selected results.
- Keep useful facts in personal memory for later conversations.

## Architecture

The browser app uses Supabase Auth for identity and calls the FastAPI API with the user access token. FastAPI validates the token, applies owner scoping, and coordinates providers and persistence. The WhatsApp path enters through Kipps and a shared-secret-authenticated webhook; it resolves a sender against the verified WhatsApp link before using account data.

```mermaid
flowchart LR
  U[User] -->|HTTPS| W[React + TypeScript workspace]
  W -->|Supabase Auth session| S[Supabase Auth]
  W -->|Bearer access token| API[FastAPI]
  API -->|JWT validation and owner scope| S
  API -->|RLS-backed data access| DB[(Supabase Postgres)]
  API --> AG[Agent orchestrator and tool registry]
  AG --> GM[Gemini]
  AG --> CAL[Google Calendar]
  AG --> MAIL[Gmail]
  AG --> WEB[ Tavily / Linkup public search ]
  KP[Kipps.AI WhatsApp agent] -->|signed/shared-secret webhook| API
  API -->|reply / CRM API| KP
  N8N[n8n workflow, optional] -->|shared-secret action request| API
  API --> DB
```

```mermaid
sequenceDiagram
  autonumber
  participant P as Person on WhatsApp
  participant K as Kipps.AI agent
  participant H as FastAPI Kipps webhook
  participant L as Verified WhatsApp link
  participant A as JARVIS agent
  participant D as Supabase
  P->>K: Send a message
  K->>H: POST inbound event + x-kipps-secret
  H->>H: Validate secret and normalize sender
  H->>L: Resolve sender phone to linked owner
  alt Sender is not linked
    H-->>K: Ask user to link account with code
  else Sender is verified
    H->>A: Process request for resolved owner
    A->>D: Read/write owner-scoped records as needed
    A-->>H: Reply and action outcome
    H-->>K: Return response for WhatsApp delivery
    K-->>P: Send assistant reply
  end
```

```mermaid
flowchart TD
  M[User message] --> AUTH[Authenticate user or trusted Kipps webhook]
  AUTH --> CTX[Resolve owner and relevant context]
  CTX --> PLAN[Gemini agent planning]
  PLAN -->|answer| RESP[Return conversational response]
  PLAN -->|tool call| POLICY[Validate tool input and action policy]
  POLICY -->|approval required| QUEUE[Persist approval request]
  QUEUE --> REVIEW[Owner reviews in workspace]
  REVIEW -->|approved| EXEC[Execute supported action]
  REVIEW -->|rejected| STOP[Record rejection]
  POLICY -->|allowed| EXEC
  EXEC --> PROVIDER[Task / Calendar / Gmail / Search / Memory service]
  PROVIDER --> STORE[Persist result and execution record]
  STORE --> RESP
```

```mermaid
flowchart LR
  API[FastAPI service] --> REPO[Repositories and services]
  REPO -->|owner-scoped reads/writes| PG[(Supabase Postgres + RLS)]
  PG -->|conversation, task, memory, approval, opportunity data| API
  API -->|authenticated API response| UI[React workspace]
  UI -->|session and actions| API
  subgraph Owner data
    PG
  end
```

```mermaid
sequenceDiagram
  participant B as Browser
  participant SA as Supabase Auth
  participant F as FastAPI
  participant R as Authorization / repositories
  participant DB as Supabase Postgres
  participant K as Kipps webhook
  B->>SA: Sign in
  SA-->>B: User access token
  B->>F: API request + Authorization: Bearer token
  F->>SA: Validate token and claims
  SA-->>F: Authenticated subject
  F->>R: Resolve owner from trusted identity
  R->>DB: Owner-scoped request (RLS applies)
  DB-->>R: Authorized records
  R-->>F: Result
  F-->>B: Response
  K->>F: Inbound event + x-kipps-secret
  F->>F: Validate secret; map verified sender phone to owner
```

## How We Used Kipps.AI

Kipps.AI provides the WhatsApp-facing agent and event boundary. JARVIS remains responsible for resolving a linked account, applying application authorization, coordinating tools and persisting workspace outcomes. This separation keeps WhatsApp delivery from becoming an authorization shortcut.

### WhatsApp AI agent and webhook

Configure a Kipps workflow to send inbound messages to `POST /api/v1/webhooks/kipps/inbound` and include the configured shared secret in `x-kipps-secret`. The backend authenticates the webhook, normalizes the sender number and resolves it through the verified WhatsApp link table. An unlinked sender is directed through account linking; an arbitrary `user_id` or user-supplied phone is not a trusted identity source for this path.

The verified owner and sender context are passed into the JARVIS agent. JARVIS returns a response for Kipps to deliver. Keep the secret in the Kipps/backend secret store; never put it in browser code or commit it.

### Function calling and action execution

The JARVIS agent uses Gemini planning and a server-side tool registry. Supported tool handlers route to application services for task, calendar, email, web intelligence and memory operations. Kipps is the WhatsApp transport/agent integration; it is not granted unrestricted database or provider credentials.

The more general `/api/v1/jarvis/action` endpoint is part of the current API. It dispatches an allowlist of named actions through the same typed tool registry used by assistant chat. The request accepts a `phone` or `user_id` owner selector; phone resolution checks the verified WhatsApp mapping. This route is intended only for trusted server-to-server callers holding the shared secret. A shared secret authenticates the caller, not the user named in the payload, so do not expose the route or pass caller-controlled owner fields from an untrusted source. The separately supplied n8n workflow asset is an inactive template on the integration branch and is not in this `main` tree.

### n8n Master Action Engine

The Master Action Engine endpoint is `POST /api/v1/jarvis/action`. Its supported actions are `health_check`, `create_task`, `get_agenda`, `check_availability`, `create_event`, `reschedule_event`, `draft_email`, `send_email`, `search_web` and `save_memory`. It is protected by `X-Jarvis-Key` (or the accepted `X-N8N-Secret` header). Configure n8n to call the API endpoint directly; do not point it to a webhook that calls the same FastAPI route recursively.

The scheduler workflow template calls `POST /api/v1/automation/n8n/run` with `x-n8n-secret`; it is disabled by default and is not present in this `main` tree. Action replay protection is process-local and time-bounded, so it is not a durable cross-instance idempotency guarantee. In particular, do not automatically retry `draft_email` unless the deployed backend provides a durable idempotency guarantee for that write.

### WhatsApp account linking

An authenticated user starts a link flow from the workspace. JARVIS issues a short-lived one-time code; the user sends the supported `LINK <code>` format from the WhatsApp number to be linked. The backend associates that sender with the authenticated owner after verification. Subsequent inbound events use the stored sender mapping rather than a caller-supplied owner ID.

### CRM synchronization

The backend includes a Kipps CRM synchronization path for supported contact updates, tags, custom fields and stage information. It requires server-side Kipps API credentials and its configured workflow/API endpoint. CRM synchronization is not a substitute for JARVIS owner authentication, and the public search endpoint is separate from private user records.

### Persistent task management and approvals

Tasks, agent sessions, executions, memory, opportunities and approval records use Supabase-backed repositories and owner-scoped policies. When configured, Kipps requests that create tasks go through the same JARVIS services as workspace requests, so the resulting task is available to the owner in the dashboard.

Email sending and other policy-gated operations require an approval request and an owner decision before execution. Email draft creation and email sending are distinct actions. Follow-up automation also checks its configured approval state before attempting supported delivery.

## Technology stack

| Layer | Technology | Role |
| --- | --- | --- |
| Web application | React, TypeScript, Vite | Authenticated workspace and client-side navigation |
| Hosting | Vercel | Public web deployment (see live demo above) |
| API | Python, FastAPI, Pydantic | Authenticated API, validation and integration orchestration |
| Identity and data | Supabase Auth, Postgres, RLS | User sign-in and persistent owner-scoped workspace data |
| Language model | Gemini | Agent planning and supported tool selection |
| WhatsApp | Kipps.AI | WhatsApp agent, webhook delivery and CRM integration |
| Workflow automation | n8n | Optional scheduled and action workflows |
| Google services | Google OAuth, Calendar API, Gmail API | Per-user calendar and email operations |
| Public search | Tavily and Linkup | Public information and opportunity discovery |

## Get started

### Requirements

- Node.js and npm compatible with the repository lockfile.
- Python 3.12 and `pip` for the API.
- A Supabase project for authentication and persistence.
- Provider credentials only for the integrations you intend to enable.

### Clone and install

```bash
git clone https://github.com/soha-nabi/jarvis.git
cd jarvis
npm ci
cd backend
python -m venv .venv
# Activate .venv for your shell, then:
pip install -e ".[dev]"
```

### Configure environment

Create the frontend environment file from the example and copy the backend example to `backend/.env`. Never commit real values.

```bash
# From repository root
cp .env.example .env
cp backend/.env.example backend/.env
```

#### Frontend variables

| Variable | Purpose |
| --- | --- |
| `VITE_SUPABASE_URL` | Supabase project URL |
| `VITE_SUPABASE_PUBLISHABLE_KEY` | Browser-safe Supabase publishable/anon key; never use service role here |
| `VITE_API_BASE_URL` | FastAPI base URL, for example the local API origin |
| `VITE_KIPPS_WHATSAPP_PHONE` | Optional WhatsApp contact number for the UI |
| `VITE_KIPPS_WHATSAPP_BRAND` | Optional WhatsApp link label |
| `VITE_KIPPS_WHATSAPP_TOOLTIP` | Optional WhatsApp link tooltip |
| `VITE_KIPPS_WHATSAPP_PREFILL` | Optional initial WhatsApp message |
| `VITE_KIPPS_WHATSAPP_URL` | Optional explicit WhatsApp deep link |
| `VITE_KIPPS_WIDGET_SCRIPT_URL` | Optional Kipps widget script URL |
| `VITE_KIPPS_VOICE_CALL_URL` | Optional documented Kipps voice iframe URL for a configured agent |

#### Backend variables

Use `backend/.env.example` as the full source of truth. Important groups include:

| Group | Variables |
| --- | --- |
| App and CORS | `APP_NAME`, `APP_VERSION`, `ENVIRONMENT`, `LOG_LEVEL`, `CORS_ORIGINS`, `CORS_ORIGIN_REGEX` |
| Supabase | `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`, `SUPABASE_JWT_AUDIENCE`, `SUPABASE_JWT_ALGORITHMS` |
| Agent | `GEMINI_API_KEY`, `GEMINI_MODEL` |
| Google OAuth | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`, `TOKEN_ENCRYPTION_KEY` |
| Public search | `TAVILY_API_KEY`, `LINKUP_API_KEY` |
| Kipps | `KIPPS_API_KEY`, `KIPPS_WORKFLOW_WEBHOOK_URL`, `KIPPS_VOICE_WEBHOOK_URL`, `KIPPS_WEBHOOK_SECRET` |
| n8n / action hooks | `N8N_WEBHOOK_URL`, `N8N_API_KEY`, `N8N_WEBHOOK_SECRET`, `JARVIS_ACTION_KEY` |
| Guardrails | `WEBHOOK_REPLAY_WINDOW_SECONDS`, `RATE_LIMIT_REQUESTS_PER_MINUTE` |

Use long, unique server-side secrets from a secret manager in deployed environments. Supabase service-role credentials, OAuth secrets, encryption keys, Kipps/n8n secrets and provider keys must never be exposed as `VITE_` variables.

### Apply database migrations

Review and apply the SQL migrations in `supabase/migrations/` to the intended Supabase project using your normal migration workflow. Confirm that row-level security is enabled and policies are present before connecting real user data. The frontend publishable key is not a replacement for RLS.

### Run locally

```bash
# Terminal 1, from backend/
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Terminal 2, from repository root
npm run dev
```

The API exposes health probes at `/health/live`, `/health/startup` and `/health/ready`. Set `VITE_API_BASE_URL` to the API origin and configure `CORS_ORIGINS` to include the local frontend origin.

### Google, Kipps and n8n setup

- **Google:** Register the callback URI shown by the backend configuration in Google Cloud, enable the required APIs, and connect each user through the workspace OAuth flow. Configure encryption material before storing provider tokens.
- **Kipps WhatsApp:** Configure the agent to call the authenticated inbound webhook and provide the shared secret as `x-kipps-secret`. Configure the account-linking journey and ensure its link code is passed in the supported format.
- **Kipps CRM / voice:** Add the server-side Kipps API and workflow configuration for CRM sync. Voice requires the Kipps-hosted agent URL in `VITE_KIPPS_VOICE_CALL_URL`; use the documented iframe URL format in `.env.example` and `docs/KIPPS_VOICE_SETUP.md`.
- **n8n:** Import and review the workflow JSON from the integration branch only after that code is merged into the deployment. Set `JARVIS_API_BASE_URL` and `JARVIS_N8N_WEBHOOK_SECRET` in n8n credentials/environment, keep the workflow inactive during configuration, and enable it only after a safe end-to-end check.

## API overview

The OpenAPI document is served by FastAPI at `/openapi.json` in a running backend; interactive docs are available at `/docs` when enabled. The implementation includes these route families:

| Area | Routes |
| --- | --- |
| Health and identity | `/health/*`, `/api/v1/meta`, `/api/v1/me` |
| Tasks | `/api/v1/tasks` and task completion/update routes |
| Calendar and OAuth | `/api/v1/calendar/*`, `/api/v1/oauth/google/*` |
| Email | `/api/v1/email/*` including drafts and approval/send operations |
| Agent and approvals | `/api/v1/agent/message`, sessions, executions and approvals |
| Memory | `/api/v1/memory/*` |
| Public search | `/api/v1/web/search`, `/api/v1/web/opportunities/*` |
| Kipps | `/api/v1/kipps/search`, account-link, status and CRM routes; `/api/v1/webhooks/kipps/inbound` |
| n8n | `/api/v1/automation/*`, `/api/v1/jarvis/action` (trusted server-to-server action endpoint) |

Authenticated browser routes use the bearer token from Supabase Auth. Kipps and n8n server hooks use their configured shared-secret headers. Consult the route schemas and `docs/API_CONTRACTS.md` for the checked-out revision; older documentation can lag the active implementation.

## Testing and quality

Run checks from the relevant project directory:

```bash
# Frontend, repository root
npm run typecheck
npm run lint
npm run build

# Backend, backend/
pytest
ruff check app tests scripts
mypy app
python scripts/check_connections.py
```

The backend also includes local end-to-end harness scripts under `backend/scripts/local_e2e/`; they use local stubs and do not prove that external Google, Kipps, Gemini or n8n credentials work. Run only the harness applicable to your checkout and follow its script help/configuration. Integration checks against real services require explicit test accounts and provider setup.

## Security

- Browser identity is established through Supabase Auth; FastAPI validates bearer tokens and applies owner-aware access.
- Supabase RLS policies protect user-owned rows. Keep policies enabled and review them alongside any schema changes.
- Kipps inbound webhooks require a shared secret and resolve the WhatsApp owner using a verified sender mapping. The n8n action endpoint also accepts a `user_id` field after shared-secret authentication; therefore its payload owner is not independently authenticated. Keep that endpoint restricted to trusted workflow callers and do not use caller-controlled phone or user IDs as proof of identity.
- n8n/action hooks are server-to-server and must use high-entropy secrets stored outside source control.
- Google OAuth tokens are handled by the backend and encrypted using configured token encryption material.
- Approval policy gates sensitive actions such as sending email; present drafts for owner review before execution.
- Request validation, rate limits and structured error handling are part of the API boundary.
- Webhook replay protection uses a bounded in-memory store. It does not provide durable replay coordination across multiple workers or deployments; configure a shared durable store before relying on cross-instance guarantees.
- Treat tool inputs and model output as untrusted. Validate action schemas and authorization again at execution time.

For a production launch, verify provider scopes, CORS origins, RLS policies, secret rotation, webhook replay storage and approval behavior in the actual deployment environment. The action endpoint’s `user_id` payload field is a trust-boundary limitation: its shared secret does not itself verify that the requested owner belongs to the caller. Keep it behind trusted n8n infrastructure until the endpoint derives ownership from independently authenticated identity context.

## Project status and contribution

JARVIS is an active project. Some provider integrations require operator setup. The n8n workflow JSON described above is currently on the `build/functional` integration branch pending merge into `main`; the FastAPI action route itself is present in `main`.

Contributions are welcome. Please open an issue for a substantial change, include focused tests for backend behavior, and avoid committing credentials, user data or generated provider payloads. Keep product changes covered by the repository’s lint, type-check and test commands.

## License

See the repository’s license file for usage terms.

---

<div align="center">
  <sub>Built for the Kipps.AI Hackathon Season 2 · Orange, warm white and charcoal · JARVIS</sub>
</div>
