/*
# Phase 2 Additive Security Hardening (PREPARED ONLY — DO NOT APPLY WITHOUT APPROVAL)

Findings from RLS & schema review:
1. `webhook_events` table needed for persistent cross-instance webhook idempotency & replay protection (Kipps / n8n).
2. `audit_events` and `personal_activity` are append-only, but `webhook_events` should be server-only (`service_role` only; `PUBLIC`, `anon`, `authenticated` revoked) just like `oauth_connections`.
3. Add composite index on `personal_commitments (owner_id, created_at DESC)` to match `GET /api/v1/me/commitments` ordering.
*/

CREATE TABLE IF NOT EXISTS public.webhook_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  provider text NOT NULL CHECK (provider IN ('kipps', 'n8n')),
  idempotency_key text NOT NULL,
  correlation_id text,
  status text NOT NULL DEFAULT 'accepted' CHECK (status IN ('accepted', 'processed', 'failed')),
  received_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL DEFAULT (now() + interval '24 hours'),
  UNIQUE (provider, idempotency_key)
);

CREATE INDEX IF NOT EXISTS webhook_events_expires_idx ON public.webhook_events (expires_at);
CREATE INDEX IF NOT EXISTS personal_commitments_owner_created_idx
  ON public.personal_commitments (owner_id, created_at DESC);

ALTER TABLE public.webhook_events ENABLE ROW LEVEL SECURITY;
REVOKE ALL PRIVILEGES ON TABLE public.webhook_events FROM PUBLIC, anon, authenticated;
