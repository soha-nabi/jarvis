# JARVIS System Architecture

## 1. Current System Architecture

The existing system is a React + Vite frontend (`src/`) connected directly to Supabase (Auth, Postgres with RLS, Realtime) and a set of Supabase Edge Functions (`supabase/functions/`) plus the Kipps.AI WhatsApp widget (`src/components/WhatsAppToggle.tsx`).

```mermaid
flowchart LR
  User["User (Browser / WhatsApp)"]
  FE["React + Vite Frontend (src/)"]
  WA["Kipps.AI WhatsApp Widget & Agent"]
  SB_Auth["Supabase Auth & Realtime"]
  SB_DB["Supabase Postgres (RLS)"]
  SB_FN["Supabase Edge Functions (10 functions)"]
  Ext["External APIs (Google, Tavily/Linkup, OpenAI/Gemini)"]

  User --> FE
  User --> WA
  FE -->|"JWT / Anon Key"| SB_Auth
  FE -->|"RLS Queries"| SB_DB
  FE -->|"functions.invoke"| SB_FN
  WA -->|"API Function Webhook"| SB_FN
  SB_FN -->|"Service Role"| SB_DB
  SB_FN --> Ext
```

## 2. Proposed FastAPI Modular Monolith

FastAPI (`backend/app/`) owns business logic, authorization, and application state across the 5 functional engines, structured by Clean Architecture and SOLID principles.

```mermaid
flowchart TD
  Client["Frontend / Kipps Webhook / n8n"]
  MW["Middleware (Correlation ID, Timing, Redacted Logging)"]
  API["API Layer (app/api/v1 & app/health)"]
  Core["Core (Settings, DI, Exceptions, Security)"]
  Svc["Service Layer (5 Functional Engines)"]
  Domain["Domain Models & Strategies"]
  Repo["Repositories (Supabase / Postgres Persistence)"]
  Adapters["Integration Adapters (Kipps, Google, Tavily/Linkup, Gemini, n8n)"]
  Obs["Observability (Structured JSON Logs & Redaction)"]

  Client --> MW --> API
  API --> Core
  API --> Svc
  Svc --> Domain
  Svc --> Repo
  Svc --> Adapters
  MW -.-> Obs
  Svc -.-> Obs
  Adapters -.-> Obs
```

## 3. System Communication (Frontend, FastAPI, Supabase, n8n, Kipps.AI)

```mermaid
sequenceDiagram
  participant U as User
  participant FE as React Frontend
  participant K as Kipps.AI (WhatsApp)
  participant API as FastAPI Backend
  participant N8N as n8n Automation
  participant SB as Supabase (Auth & DB)

  U->>FE: Sign in via Supabase Auth
  FE->>SB: Authenticate (JWT)
  FE->>API: API Request + Bearer JWT
  API->>SB: Verify User & Enforce Ownership/RLS
  API-->>FE: Standardized JSON Response

  U->>K: WhatsApp Message / Voice Note
  K->>API: Signed Webhook Payload
  API->>SB: Persist Commitments / Memory / Approvals
  N8N->>API: Scheduled Trigger (Reminders / Agenda)
  API->>K: Trigger Approved WhatsApp Template / Stage Sync
```

## 4. Incremental Edge Function Migration Strategy

Existing Supabase Edge Functions remain intact until their FastAPI replacements are implemented, tested, and verified:

```mermaid
flowchart LR
  FE["Frontend (src/lib/jarvisEngine.ts)"]
  Legacy["Existing Supabase Edge Functions"]
  FastAPI["FastAPI /api/v1/* Endpoints"]

  FE -->|"Phase 1: Preserved"| Legacy
  FE -->|"Phase 2+: Gradual Cutover per Engine"| FastAPI
```

| Existing Edge Function | Target FastAPI Module | Migration Status |
|---|---|---|
| Auth & RLS Gateway | `app/core/security.py`, `app/core/authorization.py`, `app/integrations/supabase_client.py` | **Phase 2 Implemented (Verified)** |
| `whatsapp-link`, `kipps-webhook`, `kipps-sync` | `app/integrations/kipps` + `app/api/v1/whatsapp` | Security hooks ready (Engine in Future Phase) |
| `nl-extract`, `automation-runner`, `approval-execute` | `app/services/tasks` + `app/agents` | Preserved (Future Phase) |
| `google-oauth`, `calendar-actions` | `app/services/calendar` + `app/integrations/google` | Token encryptor ready (Engine in Future Phase) |
| `gmail-actions` | `app/services/email` + `app/integrations/google` | Preserved (Future Phase) |
| `web-search` | `app/services/intelligence` + `app/integrations/search` | Preserved (Future Phase) |
