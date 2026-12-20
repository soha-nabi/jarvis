# JARVIS — Integration Status & Credential Checklist

Last updated: 2026-12-19

## Summary of Implemented Architecture

All existing visual identity, colors (`#f7f8f6`, `#ff7316`, `#101817`, `#111917`), typography (`Space Grotesk`, `DM Sans`), layouts, animations, and landing-page sections were preserved untouched.

### Database (Additive Migrations — No Data Deleted)
- `supabase/migrations/20261215144634_20261215_create_jarvis_support_schema.sql` — existing (applied to Supabase)
- `supabase/migrations/20261215144700_20261215_restrict_jarvis_data_access.sql` — existing (applied to Supabase)
- `supabase/migrations/20261215144718_20261215_make_jarvis_audit_append_only.sql` — existing (applied to Supabase)
- `supabase/migrations/20261215151858_optimize_rls_and_foreign_key_indexes.sql` — existing (applied to Supabase)
- `supabase/migrations/20261218122920_20261218120000_create_personal_intelligence_data.sql` — existing (applied to Supabase)
- `supabase/migrations/20261218123808_create_personal_notes.sql` — existing (applied to Supabase)
- `supabase/migrations/20261219123000_jarvis_hackathon_architecture.sql` — **NEW (needs push)**: adds `whatsapp_links`, `kipps_contacts`, `scheduled_followups`, `approval_requests`, `opportunities`, `calendar_events`, `email_drafts`, `integration_status`, server-only `oauth_connections`, strict RLS, and Realtime publication entries.
- `supabase/migrations/20261219123010_jarvis_cron_extensions.sql` — **NEW (needs push)**: enables `pg_cron` & `pg_net` with activation SQL template for `automation-runner`.

### Supabase Edge Functions (`supabase/functions/`)
Grounded strictly in official Kipps.AI docs (`https://docs.kipps.ai/`):
- Credential check: `GET https://backend.kipps.ai/test/` with `Authorization: Api-Key <key>`
- Contact create/update & workflow trigger: `POST <KIPPS_WORKFLOW_WEBHOOK_URL>` with `Authorization: Api-Key <key>`

Functions created (all server-side secrets only, ready to deploy):
1. `whatsapp-link` — generates 6-digit linking codes & revokes links
2. `kipps-webhook` — inbound webhook from Kipps AI Agent API Function (`LINK <code>` verification, trusted sender mapping, NL extraction, commitment/goal/memory/approval creation, CRM stage update)
3. `kipps-sync` — verifies Kipps API key, triggers Kipps Workflow Campaign webhook for contact create/update, custom fields, tags, stage transitions, and optional `voice_fallback`
4. `nl-extract` — extracts structured commitments/goals/notes/email approvals using OpenAI/Gemini when configured, or deterministic rule-based parser otherwise
5. `google-oauth` — per-user Google OAuth flow (Calendar + Gmail scopes) storing encrypted tokens in server-only `oauth_connections`
6. `calendar-actions` — Google Calendar sync, event creation, and overlap conflict detection (transparently saves locally if Google not yet connected)
7. `gmail-actions` — Gmail message listing, draft creation, and send **strictly gated by `approval_requests.status = 'approved'`**
8. `web-search` — live web search via **Tavily** or **Linkup** saving real URLs to `opportunities`
9. `approval-execute` — approve/reject execution handler for consequential external actions
10. `automation-runner` — Cron worker dispatching due `scheduled_followups` (`jarvis_commitment_reminder`, `jarvis_completion_check`, `jarvis_daily_agenda`), honestly marking `awaiting_template_approval` or `awaiting_webhook_config` when blocked

### Frontend (`src/`)
- Kipps.AI floating WhatsApp widget (`window.kippsWaConfig` + `whatsappagent.js`) embedded cleanly in `src/components/WhatsAppToggle.tsx` with single floating button in viewport.
- Full 13-module authenticated dashboard (`src/components/PersonalWorkspace.tsx`) with **Supabase Realtime** subscriptions (`postgres_changes`), WhatsApp linking UI, Kipps CRM stage/tags sync + voice fallback button, NL capture bar, calendar conflict detection, Gmail draft approval flow, live opportunity search, and template approval tracker.

---

## Dependency & Credentials Checklist (Missing Secrets)

Set all server-side secrets via **Supabase Dashboard → Edge Functions → Secrets** (or `supabase secrets set KEY=VALUE`). Never put them in `.env` with a `VITE_` prefix.

| Secret / Credential | Required For | Where to Obtain | Status |
|---|---|---|---|
| `KIPPS_API_KEY` | Kipps API credential check & Workflow Trigger auth (`Authorization: Api-Key <key>`) | Kipps.AI Dashboard → **Developer → Access Developer Tools** | Missing |
| `KIPPS_WORKFLOW_WEBHOOK_URL` | Contact create/update, custom fields, stage transitions, WhatsApp template dispatch | Kipps.AI Dashboard → **Campaigns → Add Campaign → Workflow Setup → API / Webhook Trigger Node → Copy Your Webhook URL** | Missing |
| `KIPPS_VOICE_WEBHOOK_URL` | Optional outbound AI voice fallback workflow | Same as above, on a Workflow Campaign connected to an **Outbound Phone Call** node | Missing (optional) |
| `KIPPS_WEBHOOK_SECRET` | Authenticate inbound calls from Kipps Agent API Function → `kipps-webhook` | Generate any strong random secret; paste in both Supabase Secrets and Kipps API Function header `x-kipps-secret` | Missing |
| `TOKEN_ENCRYPTION_KEY` | AES-GCM encryption of per-user Google OAuth tokens in `oauth_connections` | Generate with `openssl rand -base64 32` | Missing |
| `GOOGLE_CLIENT_ID` | Individual user Google Calendar & Gmail OAuth | Google Cloud Console → **APIs & Services → Credentials → Create OAuth 2.0 Client ID (Web application)** | Missing |
| `GOOGLE_CLIENT_SECRET` | Same as above | Same as above | Missing |
| `GOOGLE_REDIRECT_URI` | Google OAuth callback URL | Set to `https://pwgmrfqwwwebivnbqajk.supabase.co/functions/v1/google-oauth?callback=1` | Missing |
| `APP_URL` | Post-OAuth redirect back to frontend | `http://localhost:5173` (local) or your production URL | Missing |
| `TAVILY_API_KEY` or `LINKUP_API_KEY` | Live web search for Opportunity Intelligence | https://tavily.com/ or https://linkup.so/ dashboard | Missing |
| `OPENAI_API_KEY` or `GEMINI_API_KEY` | LLM-powered NL extraction (falls back to deterministic parser without it) | https://platform.openai.com/ or https://aistudio.google.com/ | Missing (optional) |
| `CRON_SECRET` | Protect `automation-runner` endpoint called by `pg_cron` | Generate any strong random secret | Missing |

### Already Configured (`.env`)
- `VITE_SUPABASE_URL` = `https://pwgmrfqwwwebivnbqajk.supabase.co`
- `VITE_SUPABASE_PUBLISHABLE_KEY` = configured
- `VITE_KIPPS_WHATSAPP_PHONE` = `15559406655`
- `VITE_KIPPS_WHATSAPP_BRAND` = `jarvis`
- `VITE_KIPPS_WHATSAPP_TOOLTIP` = configured
- `VITE_KIPPS_WHATSAPP_PREFILL` = configured
- `VITE_KIPPS_WIDGET_SCRIPT_URL` = `https://d3fauc22xtbmpo.cloudfront.net/whatsappagent.js`

---

## WhatsApp Templates Status (Meta Approval Pending)

| Template Name | Purpose | Current Meta Status |
|---|---|---|
| `jarvis_commitment_reminder` | Pre-deadline reminder with task & due time | **Pending approval** |
| `jarvis_completion_check` | Post-deadline completion check / reschedule prompt | **Pending approval** |
| `jarvis_daily_agenda` | Morning agenda summary | **Pending approval** |

Once approved by Meta, sync templates in **Kipps → WhatsApp Agent → Templates → Sync with Meta** and mark `template_approval_status = 'approved'` in `scheduled_followups` / automation workflow.

---

## Manual Deployment Steps (Remaining Blockers)

1. **Reconnect Supabase plugin / CLI** (MCP session expired during server restart, and `supabase` CLI is not installed locally) and apply:
   - `supabase/migrations/20261219123000_jarvis_hackathon_architecture.sql`
   - `supabase/migrations/20261219123010_jarvis_cron_extensions.sql`
2. **Deploy Edge Functions:**
   ```bash
   npx supabase login
   npx supabase link --project-ref pwgmrfqwwwebivnbqajk
   npx supabase functions deploy whatsapp-link kipps-webhook kipps-sync nl-extract google-oauth calendar-actions gmail-actions web-search approval-execute automation-runner
   ```
3. **Add Supabase Edge Function Secrets** from the table above.
4. **Configure Kipps.AI Dashboard:**
   - Create a Workflow Campaign with **API / Webhook Trigger** → connect to **WhatsApp Template** nodes (once Meta approves the 3 templates) and optional **Outbound Phone Call** node.
   - In your **WhatsApp AI Agent → Functions → + Add Function → API Function**, point it to:
     `https://pwgmrfqwwwebivnbqajk.supabase.co/functions/v1/kipps-webhook`
     with header `x-kipps-secret: <KIPPS_WEBHOOK_SECRET>` and payload attributes `{ phone, message, profile_name, channel }`.
   - Start the Workflow Campaign (paused campaigns ignore webhook requests per Kipps docs).
5. **Activate `pg_cron`:** Uncomment and run the `cron.schedule(...)` block in `20261219123010_jarvis_cron_extensions.sql` with your real `CRON_SECRET`.
6. **Optional Security Hardening:** Enable **Leaked Password Protection** in Supabase Dashboard → Authentication → Password Security (flagged as `WARN` by Supabase security advisor).

---

## Verification Results

- `npm run typecheck` — passed
- `npm run lint` — passed
- `npm run build` — passed
- `vite preview` HTTP probe — `200 OK`
- Built bundle contains `kippsWaConfig`, `whatsappagent.js`, and `15559406655`
- Supabase unauthenticated REST checks on `personal_commitments`, `personal_goals`, `personal_activity`, `personal_notes` — `401 permission denied` (RLS & anon revocation verified)
- Live Kipps webhook, Google OAuth, Gmail send, and Tavily/Linkup calls — **not executed live** because the credentials listed above are not yet provided and the new Edge Functions are not yet deployed.
