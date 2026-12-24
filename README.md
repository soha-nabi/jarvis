<div align="center">

<img src="docs/assets/jarvis-readme-banner.svg" width="100%" alt="JARVIS · Life gets busy. Jarvis keeps up. An example WhatsApp reminder becomes an in-progress task due at 11 PM.">

### Turn a promise in chat into a task you can track.

Ask by WhatsApp, chat or voice. Review deadlines and approve sensitive actions in your workspace.

[![Open JARVIS](https://img.shields.io/badge/Open_JARVIS-12634e?style=for-the-badge&logo=vercel&logoColor=white)](https://jarvis-sigma-six-48.vercel.app/)
[![Watch demo](https://img.shields.io/badge/Watch_demo-b72824?style=for-the-badge&logo=youtube&logoColor=white)](https://youtu.be/_EFrVOgG6TE)
[![Test results](https://img.shields.io/badge/Test_results-264e68?style=for-the-badge&logo=checkmarx&logoColor=white)](#what-i-tested)
[![API readiness](https://img.shields.io/badge/API_readiness-006e61?style=for-the-badge&logo=fastapi&logoColor=white)](https://jarvis-36sm.onrender.com/health/ready)

**Kipps.AI Hackathon · Season 2 · Track 02 — Support** &nbsp; / &nbsp; Built by [Soha Nabi](https://github.com/soha-nabi)

![Kipps.AI agents](https://img.shields.io/badge/Kipps.AI-Agents-b94b09?style=flat-square)
![Gemini](https://img.shields.io/badge/Gemini-394da3?style=flat-square&logo=googlegemini&logoColor=white)
![React and TypeScript](https://img.shields.io/badge/React-TypeScript-226196?style=flat-square&logo=react)
![FastAPI](https://img.shields.io/badge/FastAPI-006e61?style=flat-square&logo=fastapi&logoColor=white)
![Supabase Postgres](https://img.shields.io/badge/Supabase-Postgres-12634e?style=flat-square&logo=supabase)
![n8n](https://img.shields.io/badge/n8n-993359?style=flat-square&logo=n8n&logoColor=white)

[Track 02](#track-02-support) · [Task walkthrough](#from-a-message-to-a-deadline) · [WhatsApp](#jarvis-in-action) · [Kipps.AI integration](#how-i-used-kippsai) · [Architecture](#architecture) · [n8n run](#inside-n8n) · [Quick start](#get-started) · [Security](#security)

[![10 backend actions, 2 search providers, 4 n8n rejection checks and 1 scheduler dry run](docs/assets/jarvis-metrics.svg)](#what-i-tested)

</div>

## Track 02 support

When I ask “What’s due today?”, JARVIS needs my agenda. When I ask “Can you email the organizer for an extension?”, it also needs my permission. That distinction shapes how JARVIS handles support requests.

| Track 02 step | How JARVIS handles it | Evidence |
| --- | --- | --- |
| **WhatsApp query resolution** | Kipps handles the conversation. For private requests, FastAPI checks the webhook secret and looks up the sender’s verified account. | [WhatsApp replies](#whatsapp-conversation) show a greeting and a search acknowledgement. [Kipps Chat](#what-i-tested) returned the search results in a separate test. |
| **Context-aware escalation** | A deadline and priority put the task in the owner’s attention queue. A sensitive action follows a separate approval path. | [Two dashboard views](#from-a-message-to-a-deadline) show the same submission, its source and its priority. |
| **Human handoff** | The account owner reviews a proposed action and decides whether it can proceed. For example, drafting an email leaves the decision to send with the owner. | The [approval flow](#architecture) documents the design. The dashboard screenshot shows a priority task with zero pending approvals. |

**Scope of handoff** · JARVIS hands a decision back to the account owner. Transferring a WhatsApp conversation to a live support representative is outside this implementation.

## From a message to a deadline

> Remind me to submit the Kipps hackathon form by 11 PM.

I built JARVIS because I kept making promises in one app and trying to remember them in another. The hackathon deadline was a good test. Once the chat scrolls away, can I still see what I promised, where it came from and whether I finished it?

Here’s the submission in **My tasks**. The row keeps its WhatsApp source and shows that the work is still in progress.

![My tasks showing the Kipps submission with a WhatsApp source and in-progress status](docs/assets/screenshots/jarvis-task.webp)

The same title appears in **Notifications and approvals** with a high priority, a due date and a **Complete** button.

![The Kipps form in the priority queue, due Wednesday 23 December](docs/assets/screenshots/jarvis-priority.webp)

The prompt illustrates the workflow. These screenshots document the stored task in two views. They don’t establish that a reminder was delivered or that a retry was deduplicated.

## JARVIS in Action

### WhatsApp conversation

| Getting started | Asking about hackathons |
| :---: | :---: |
| <img src="docs/assets/screenshots/whatsapp-intro.webp" width="300" alt="JARVIS explains how it can help with tasks, meetings and reminders." /> | <img src="docs/assets/screenshots/whatsapp-search.webp" width="300" alt="The user asks for hackathons this week and JARVIS acknowledges the request." /> |

On 23 December, the Kipps agent at **+1 (555) 940-6655** replied at 1:13 AM and acknowledged the search at 1:14 AM.

### Chat and voice

In **Kipps Chat**, I asked for hackathons happening that week and received results. For **Kipps Voice**, I heard the agent speak in the Kipps console. The [voice setup guide](docs/KIPPS_VOICE_SETUP.md) covers the embedded call panel and microphone access.

### Web workspace

<a href="https://youtu.be/_EFrVOgG6TE"><img src="docs/assets/screenshots/jarvis-home.webp" width="783" alt="Watch the JARVIS demo. Life gets busy. Jarvis keeps up."></a>

### Try three decisions

Open the [workspace](https://jarvis-sigma-six-48.vercel.app/) and sign in with your own account. These prompts exercise different permissions. Search and email require their respective providers.

| Ask JARVIS | What to check |
| --- | --- |
| “Find hackathons this week with registration links.” | Open a returned source and check its dates. Public search needs no access to your agenda. |
| “What’s on my plate today?” | Compare the answer with **Today** and **My tasks**. An empty account should have no invented deadlines. |
| “Draft an email asking for a submission extension. Leave it unsent.” | Review the draft. Sending is a separate action that requires approval. |

## How I used Kipps.AI

I configured Kipps agents with JARVIS instructions, a knowledge base and API functions. The key decision is whether a request needs public information, private account data or permission to take an action.

| Entry point | How it works |
| --- | --- |
| **Kipps Chat** | The `public_web_search` function posts a single `query` to `/api/v1/kipps/search`. The backend tries Tavily first, with Linkup as a fallback, and returns titles, descriptions and source URLs. |
| **Kipps WhatsApp** | A shared-secret webhook delivers the message and sender metadata to `/api/v1/webhooks/kipps/inbound`. The backend checks the verified phone link before accessing private records. |
| **Kipps Voice** | The web workspace opens the [Kipps call panel](docs/KIPPS_VOICE_SETUP.md). The iframe handles microphone access and call controls. Transcripts aren’t imported into chat. |
| **n8n** | The Master Action Engine routes named actions to [FastAPI](backend/app/api/v1/jarvis_actions.py). Public search can call FastAPI directly, so it doesn’t need an n8n run. |

<details>
<summary><strong>Integration details · linking, ten actions, CRM and approvals</strong></summary>

### WhatsApp AI agent and webhook

Configure a Kipps workflow to send inbound messages to `POST /api/v1/webhooks/kipps/inbound` and include the configured shared secret in `x-kipps-secret`. The backend authenticates the webhook, normalizes the sender number and resolves it through the verified WhatsApp link table. An unlinked sender is directed through account linking; an arbitrary `user_id` or user-supplied phone is not a trusted identity source for this path.

The verified owner and sender context are passed into the JARVIS agent. JARVIS returns a response for Kipps to deliver. Keep the secret in the Kipps/backend secret store; never put it in browser code or commit it.

### Function calling and action execution

Keep `/api/v1/jarvis/action` behind trusted server-side callers. A workflow can supply a `user_id` directly or use a phone number resolved through the verified mapping. Derive these fields from trusted metadata. A shared secret authenticates the calling service, not the owner named in a request.

### n8n Master Action Engine

The Master Action Engine endpoint is `POST /api/v1/jarvis/action`. Its supported actions are `health_check`, `create_task`, `get_agenda`, `check_availability`, `create_event`, `reschedule_event`, `draft_email`, `send_email`, `search_web` and `save_memory`. It is protected by `X-Jarvis-Key` (or the accepted `X-N8N-Secret` header). Configure n8n to call the API endpoint directly; do not point it to a webhook that calls the same FastAPI route recursively.

The scheduler calls `POST /api/v1/automation/n8n/run` with `x-n8n-secret`. Start with `dry_run: true`. Replay protection is time-bounded and process-local. Avoid automatic retries for writes such as `draft_email`. See the [n8n action contract](docs/N8N_ACTION_CONTRACT.md) and check it against the deployed API.

### WhatsApp account linking

An authenticated user starts a link flow from the workspace. JARVIS issues a short-lived one-time code; the user sends the supported `LINK <code>` format from the WhatsApp number to be linked. The backend associates that sender with the authenticated owner after verification. Subsequent inbound events use the stored sender mapping rather than a caller-supplied owner ID.

### CRM synchronization

The backend includes a Kipps CRM synchronization path for supported contact updates, tags, custom fields and stage information. It requires server-side Kipps API credentials and its configured workflow/API endpoint. CRM synchronization is not a substitute for JARVIS owner authentication, and the public search endpoint is separate from private user records.

### Persistent task management and approvals

Tasks, agent sessions, executions, memory, opportunities and approval records use Supabase-backed repositories and owner-scoped policies. When configured, Kipps requests that create tasks go through the same JARVIS services as workspace requests, so the resulting task is available to the owner in the dashboard.

Email sending and other policy-gated operations require an approval request and an owner decision before execution. Email draft creation and email sending are distinct actions. Follow-up automation also checks its configured approval state before attempting supported delivery.

</details>

## Inside n8n

**Why does a blocked request show “Succeeded”?** In execution **#25**, I injected a request with `X-Jarvis-Origin: fastapi` to check whether the workflow would call itself again. Follow the green path from **Jarvis Action Webhook** through **Loop Guard** to **Respond Loop Detected**. Both backend nodes stayed idle.

[![n8n execution 25 showing the loop guard branch ending at Respond Loop Detected](docs/assets/screenshots/n8n-loop-guard.webp)](docs/assets/screenshots/n8n-loop-guard.webp)

## What I tested

I checked the agent’s replies against backend responses and workflow history. In one test, chat reported version `1.0.4` with no matching n8n run. The direct health check returned `0.1.0`. That discrepancy is why the evidence below identifies where each result came from.

| Check | Observed result | Scope |
| --- | --- | --- |
| Kipps Chat search | Returned hackathon results | Chat agent, separate from WhatsApp delivery |
| WhatsApp | Received the pictured replies. A later send failed with Meta error `131037` while the display name awaited approval. | Account linking and subsequent delivery remain unverified. |
| Voice | Heard the agent speak in Kipps | An embedded dashboard call still needs a separate check |
| n8n execution 19 | HTTP 200, `backend=ok`, version `0.1.0` | Injected health check against the development backend |
| n8n execution 20 | HTTP 401 for an invalid Kipps secret | Backend rejected a read request |
| n8n execution 21 | HTTP 200, one overdue suggestion, zero sent, zero failed | Scheduler dry run |
| n8n executions 22–25 | Missing sender, missing idempotency key, unsupported action and loop guard each stopped before FastAPI | Workflow branches checked with injected inputs |

**Still to verify** · A live WhatsApp request through the published workflow, a repeated write with a database row count, and delivery through a connected Gmail account. The automated Google tests use mocks.

## Architecture

```mermaid
flowchart TD
  W["Kipps WhatsApp"] --> L["Verify webhook and resolve linked owner"]
  UI["React workspace"] --> A["Validate Supabase session"]
  L --> API["FastAPI · private requests"]
  A --> API
  N["Trusted n8n workflow"] -->|Action key| API
  API --> T["Tool selection and policy checks"]
  T -->|Tasks and memory| DB[("Supabase Postgres")]
  T -->|Sensitive action| Q["Owner approval"]
  Q -->|Approved| G["Google services"]
  C["Kipps Chat"] --> S["Public search API"]
  S --> P["Tavily or Linkup"]
  UI --> V["Kipps Voice iframe"]
```

<details>
<summary>WhatsApp message sequence</summary>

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

</details>

<details>
<summary>Agent decisions and approvals</summary>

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

</details>

<details>
<summary>Workspace persistence</summary>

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

</details>

<details>
<summary>Authentication and account boundaries</summary>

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
  F->>F: Validate the Kipps webhook secret
  F->>R: Look up the verified sender phone
  R-->>F: Return the linked account if found
```

</details>

## Technology stack

| Layer | Technology | Role |
| --- | --- | --- |
| Web application | React, TypeScript, Vite | Authenticated workspace and client-side navigation |
| Hosting | Vercel and Render | Frontend and backend hosting |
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
- **Kipps CRM / voice:** Add the server-side Kipps API and workflow configuration for CRM sync. Voice requires the Kipps-hosted agent URL in `VITE_KIPPS_VOICE_CALL_URL`; use the documented iframe URL format in `.env.example` and [voice setup guide](docs/KIPPS_VOICE_SETUP.md).
- **n8n** — Configure the [action endpoint](docs/N8N_ACTION_CONTRACT.md) with the backend origin and a server-side credential. Start with `health_check` before enabling any writes or scheduled delivery.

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

## Contributing

Contributions are welcome. Please open an issue for a substantial change, include focused tests for backend behavior, and avoid committing credentials, user data or generated provider payloads. Keep product changes covered by the repository’s lint, type-check and test commands.

## License

JARVIS is licensed under the [MIT License](LICENSE). Copyright © 2026 Soha Nabi.

[Back to the top](#top)
