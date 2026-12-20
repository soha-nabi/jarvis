# JARVIS Security Architecture

## 1. Authentication (Supabase Auth + JWT Verification)
- **Mechanism:** Supabase Auth issues asymmetric **ES256** JWTs (verified live via `https://pwgmrfqwwwebivnbqajk.supabase.co/auth/v1/.well-known/jwks.json`).
- **Verification Rules (`app/core/security.py`):**
  - Bearer token extracted via `HTTPBearer`.
  - Signing algorithm restricted to configured `SUPABASE_JWT_ALGORITHMS` (`ES256`, `RS256`, `HS256`); `"none"` is always rejected.
  - Signature verified against cached JWKS keys (auto-refresh on unknown `kid`) or `SUPABASE_JWT_SECRET` for HS256.
  - Validates `exp` (with 5s leeway), `iss == <SUPABASE_URL>/auth/v1`, `aud == "authenticated"`, and required `sub` UUID.
  - Missing/invalid/expired tokens return `HTTP 401`.

## 2. Authorization & User Isolation
- **Identity Source:** Derived strictly from verified JWT `sub` (`AuthenticatedUser.user_id`), never from request payloads.
- **Role-Based Access (`app/core/authorization.py`):** `require_roles(...)` is deny-by-default and inspects `role` and `app_metadata` only (never user-editable `user_metadata`).
- **Ownership & RLS:** Repositories forward the caller's Bearer JWT to Supabase PostgREST so Postgres RLS (`owner_id = (select auth.uid())`) is enforced at the database layer, **and** `enforce_resource_ownership()` re-validates `owner_id == user.user_id` in Python. Violations return `HTTP 403`.
- **Service Role:** Never exposed to the frontend. Any future server-only operations using `service_role` must explicitly call `enforce_resource_ownership()`.

## 3. External Webhook & Integration Security
- **Kipps.AI (`verify_kipps_webhook`):** Constant-time comparison (`hmac.compare_digest`) of `x-kipps-secret` against `KIPPS_WEBHOOK_SECRET` (per Kipps API Function custom header docs).
- **n8n (`verify_n8n_webhook`):** Constant-time comparison of `x-n8n-secret` (or `Authorization: Bearer`) against `N8N_WEBHOOK_SECRET`.
- **Replay & Idempotency (`app/core/webhook_security.py`):** Validates `X-Webhook-Timestamp` within `WEBHOOK_REPLAY_WINDOW_SECONDS` (300s) and rejects duplicate `X-Idempotency-Key` / `X-Request-Id` with `HTTP 409`. Persistent cross-instance backing table `public.webhook_events` is prepared in `supabase/migrations/20261219153000_phase2_security_hardening.sql` (unapplied).
- **Rate Limiting (`app/core/rate_limit.py`):** Sliding-window per-IP rate limiter (`HTTP 429`). Deployment strategy: use Redis/Upstash-backed store behind reverse proxy for multi-replica production.
- **OAuth Token Encryption (`app/core/crypto.py`):** `AesGcmTokenEncryptor` (AES-256-GCM) compatible with `public.oauth_connections` (`service_role` only).

## 4. Security Logging & Redaction
- All auth attempts, JWT rejections, RBAC/ownership decisions, webhook auth failures, and DB connection errors log with `request_id` and `correlation_id`.
- `app/observability/redaction.py` masks `Bearer`, `Api-Key`, JWTs, `sb_*`, `AIza*`, `sk-*`, and sensitive keys.

## 5. RLS Review Findings
- Existing `public.personal_commitments`, `personal_goals`, `personal_activity`, `personal_notes`, `whatsapp_links`, `kipps_contacts`, `scheduled_followups`, `approval_requests`, `opportunities`, `calendar_events`, `email_drafts` isolate rows by `owner_id = (select auth.uid())`.
- `public.oauth_connections` revokes all access from `PUBLIC`, `anon`, and `authenticated`.
- Gap addressed in unapplied `20261219153000_phase2_security_hardening.sql`: added server-only `public.webhook_events` table and `personal_commitments (owner_id, created_at DESC)` index.
- Remaining Supabase dashboard recommendation: enable **Leaked Password Protection** in Supabase Auth settings.
