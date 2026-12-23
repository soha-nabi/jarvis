# JARVIS

A WhatsApp assistant that actually keeps track of your life instead of just talking about it. You message it like a person. It saves what you told it, changes things when you change your mind, and tells you what is coming up next.

Built for the Kipps.AI Agentic AI Hackathon, Season 2. The problem it solves sits in customer support: the person on the other end is a customer with a request, and the agent has to resolve it rather than chat.

**The agent is live on WhatsApp** at +1 555-940-6655.
**See it work:** the walkthrough video linked in the submission form shows the whole loop in one take - message in, record saved, record changed, follow-up out.
**Dashboard:** React + Vite front end over Supabase, in `src/`.
**Backend:** FastAPI, five engines, in `backend/`.

---

## The problem

A student or a working professional keeps their life in five places: WhatsApp, a notes app, a calendar, a to-do list, and their head. The reminders they set are dumb - they fire once, they do not know whether the thing got done, and they never connect to anything else. A chatbot that answers questions adds a sixth place to check.

JARVIS is the other approach: the assistant is the place you already message, and every message that contains an intention becomes a row you can see, change and complete.

---

## What it does

Message the number:

> "remind me to submit the Kipps form tomorrow"

The agent looks up what is already on your plate, saves the commitment with a due date, confirms it in one line, and tells you what else is due. Say "done" and it moves the commitment to completed. Say "I am 40% through the JARVIS goal" and the goal's progress moves.

The dashboard at `src/` shows the same rows: commitments with status and priority, goals with progress, and an activity log of everything the assistant did on your behalf.

---

## Dual channel: Kipps.AI and WhatsApp

The workflow is not a WhatsApp bot with a database bolted on. It uses both halves of the Kipps platform, which is what the hackathon requires:

**WhatsApp agent.** A Kipps agent named `jarvis` is attached to a live WhatsApp Business number. It holds the conversation, decides when to act, and calls six API functions:

| Kipps function | What it does |
| --- | --- |
| `jarvis_bot_link` | Links a WhatsApp number to an account by emailing a sign-in link |
| `jarvis_bot_context` | Returns what is overdue, due today, due this week, open count, and goals |
| `jarvis_bot_add_commitment` | Saves a commitment with title, priority and due date |
| `jarvis_bot_update_commitment` | Moves a commitment to planned, in_progress, completed or snoozed |
| `jarvis_bot_add_goal` | Saves a goal with a timeframe |
| `jarvis_bot_update_goal_progress` | Sets goal progress from 0 to 100 |

**Kipps CMS.** The same account holds the contacts, the conversation inbox and the CRM sync, so a conversation is visible to a human as well as to the agent.

---

## The three automated steps

The hackathon asks for SAVE, ACTION and FOLLOW-UP. Here is where each one actually happens.

| Step | What it means here | Where it lives |
| --- | --- | --- |
| **SAVE** | The commitment, the goal and an activity entry are written against the owner's account | `jarvis_bot_add_commitment`, `jarvis_bot_add_goal`, `personal_activity` insert |
| **ACTION** | State actually changes: status transitions, progress updates, due dates, completion timestamps | `jarvis_bot_update_commitment`, `jarvis_bot_update_goal_progress`, `backend/app/services/task_service.py` |
| **FOLLOW-UP** | The agent comes back with what is overdue or due soon, and scheduled nudges run through the automation endpoint | `jarvis_bot_context`, `backend/app/services/automation_service.py`, `/api/v1/automation/n8n/run` |

Nothing in the flow is a canned reply. If a function call fails, the agent says so instead of pretending the write happened.

---

## Architecture

```mermaid
flowchart LR
  U["User on WhatsApp"] --> K["Kipps.AI agent 'jarvis'"]
  K -->|"6 API functions"| API["JARVIS service"]
  API -->|"secret key, owner-scoped"| DB["Supabase Postgres (RLS)"]
  FE["React + Vite dashboard"] -->|"JWT"| DB
  N8N["n8n schedule"] -->|"x-n8n-secret"| BE["FastAPI backend (5 engines)"]
  BE --> DB
  K -.->|"webhook"| BE
```

- `src/` - React + Vite dashboard. Supabase Auth, RLS-scoped reads, commitments, goals, activity, second brain notes.
- `backend/` - FastAPI modular monolith: task, calendar, email, web intelligence and memory engines, plus the agent orchestrator, the Kipps and n8n integrations, health endpoints, correlation IDs and redacted structured logs. See `docs/ARCHITECTURE.md` and `docs/API_CONTRACTS.md`.
- `supabase/functions/` - the ten Edge Functions the dashboard still uses directly: `whatsapp-link`, `kipps-webhook`, `kipps-sync`, `nl-extract`, `web-search`, `gmail-actions`, `calendar-actions`, `google-oauth`, `automation-runner`, `approval-execute`.
- `supabase/migrations/` - the schema, including the RLS policies that scope every row to its owner.

---

## How Kipps.AI is used

1. **Agent.** A Kipps WhatsApp agent named `jarvis`, on a live number, with instructions that make tool use mandatory: look up context before answering anything about tasks, save when asked to be reminded, update when the user reports a change, never claim a write that did not return `ok: true`.
2. **Six API functions.** Each is a `POST` with the sender's number in E.164 and an `X-API-Key` header. They are the only path from the conversation to the database.
3. **Linking.** A number is not trusted on first message. `jarvis_bot_link` emails a Supabase sign-in link; the number is bound to an account only after that link is opened, and a pending link is single use.
4. **CMS.** Contacts and conversation history live in Kipps, so a human can take over the same thread.
5. **Templates and automation.** Proactive nudges go through Kipps templates; scheduled work is driven by n8n calling the backend's automation endpoint.

---

## Data model

Three tables carry the product, all owner-scoped by RLS:

- `personal_commitments` - title, details, status (`planned`, `in_progress`, `completed`, `snoozed`), priority (`low`, `normal`, `high`), due date, source (`whatsapp`, `jarvis`, `manual`, ...).
- `personal_goals` - title, details, timeframe, status (`active`, `paused`, `completed`), progress 0 to 100.
- `personal_activity` - the audit trail: what the assistant did, when, and for which commitment or goal.

The link between a phone number and an account is kept in the service, not in the dashboard database, because a phone number is a credential and the dashboard tables should never hold one.

---

## Run it

Dashboard:

```bash
npm install
npm run dev
```

Backend:

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload
```

Environment: see `.env.example` at the root and `backend/.env.example`. You need a Supabase project URL, the publishable key for the front end, the secret key for server-side writes, and secrets for the Kipps and n8n webhooks.

Tests:

```bash
cd backend && pytest --cov=app
```

---

## Current status, stated plainly

Verified on 23 December 2026, against the live Supabase project and the live WhatsApp number:

- An inbound WhatsApp message reaches the agent, and the agent answers.
- The six functions read and write the real tables: a commitment created from the assistant came back with `status: in_progress`, `priority: high`, `source: whatsapp`; a goal came back at 35% progress; and both left activity entries.
- `jarvis_bot_context` returns real data from the account, including an overdue item.

Not finished, and not claimed:

- The FastAPI backend in `backend/` is not deployed on a public host yet. The six Kipps functions currently call a small bridge service that performs the same owner-scoped Supabase writes; the backend's own Kipps inbound webhook (`/api/v1/webhooks/kipps/inbound`) is the intended production path.
- That bridge service runs on a development machine, not on a public host, so the WhatsApp number is reachable only while that machine is awake. The video is the dependable demonstration; messaging the number is a bonus when it is up. Moving the bridge to a public host is the first item on the list after the deadline.
- WhatsApp templates for proactive nudges are created in Kipps but not yet approved, so the follow-up step currently happens inside the conversation and through the automation endpoint rather than as a template push.
