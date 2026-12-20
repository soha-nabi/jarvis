/*
# JARVIS Hackathon Personal Intelligence Architecture (Additive Migration)

1. New Tables
- `whatsapp_links`: maps Supabase Auth users (`owner_id`) to verified WhatsApp phone numbers (E.164 digits) via short-lived linking codes.
- `kipps_contacts`: tracks each user's Kipps CRM contact record, tags, custom fields, stage transitions, and last webhook sync status.
- `scheduled_followups`: persistent automated reminders/checks using the three Kipps WhatsApp templates (`jarvis_commitment_reminder`, `jarvis_completion_check`, `jarvis_daily_agenda`) plus optional voice fallback.
- `approval_requests`: human-in-the-loop approvals for consequential external actions (sending emails, rescheduling calendar events, outbound voice calls, CRM stage transitions).
- `opportunities`: live web-discovered opportunities (hackathons, grants, internships, roles, deadlines) with source URLs and relevance metadata.
- `calendar_events`: locally synced Google Calendar events for fast conflict detection and scheduling visibility.
- `email_drafts`: Gmail drafts prepared by Jarvis awaiting explicit user approval before sending.
- `oauth_connections`: **server-only** table for encrypted per-user Google OAuth tokens (no browser access; `service_role` only).
- `integration_status`: safe non-secret summary of each user's connected integrations (Google Calendar, Gmail, Kipps WhatsApp).

2. Security
- Every table has RLS enabled.
- User-facing tables isolate rows strictly to `owner_id = (select auth.uid())`.
- `oauth_connections` revokes ALL privileges from `PUBLIC`, `anon`, and `authenticated` so tokens can never be read from the browser.
- All tables are additive; existing support and personal intelligence tables/data are preserved untouched.
*/

-- 1. WhatsApp Identity Linking
CREATE TABLE IF NOT EXISTS public.whatsapp_links (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  phone_e164 text CHECK (phone_e164 IS NULL OR phone_e164 ~ '^\+?[0-9]{8,15}$'),
  display_name text,
  verification_code text,
  code_expires_at timestamptz,
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'verified', 'revoked')),
  verified_at timestamptz,
  last_inbound_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (owner_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS whatsapp_links_verified_phone_idx
  ON public.whatsapp_links (phone_e164)
  WHERE status = 'verified' AND phone_e164 IS NOT NULL;
CREATE INDEX IF NOT EXISTS whatsapp_links_verification_code_idx
  ON public.whatsapp_links (verification_code)
  WHERE status = 'pending' AND verification_code IS NOT NULL;

-- 2. Kipps CRM Contact Sync
CREATE TABLE IF NOT EXISTS public.kipps_contacts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  phone_e164 text NOT NULL,
  first_name text,
  last_name text,
  email text,
  stage text NOT NULL DEFAULT 'new' CHECK (stage IN ('new', 'onboarded', 'active', 'follow_up_due', 'needs_attention', 'completed', 'inactive')),
  tags text[] NOT NULL DEFAULT ARRAY['jarvis_user']::text[],
  custom_fields jsonb NOT NULL DEFAULT '{}'::jsonb,
  last_synced_at timestamptz,
  last_sync_status text NOT NULL DEFAULT 'pending' CHECK (last_sync_status IN ('pending', 'synced', 'failed', 'unconfigured')),
  last_sync_error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (owner_id)
);

CREATE INDEX IF NOT EXISTS kipps_contacts_owner_stage_idx ON public.kipps_contacts (owner_id, stage);

-- 3. Persistent Automated Follow-ups (3 Kipps templates + optional voice fallback)
CREATE TABLE IF NOT EXISTS public.scheduled_followups (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  commitment_id uuid REFERENCES public.personal_commitments(id) ON DELETE CASCADE,
  template_name text NOT NULL CHECK (template_name IN ('jarvis_commitment_reminder', 'jarvis_completion_check', 'jarvis_daily_agenda')),
  template_approval_status text NOT NULL DEFAULT 'pending_meta_approval' CHECK (template_approval_status IN ('pending_meta_approval', 'approved', 'rejected')),
  channel text NOT NULL DEFAULT 'whatsapp' CHECK (channel IN ('whatsapp', 'voice_fallback')),
  scheduled_for timestamptz NOT NULL,
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  status text NOT NULL DEFAULT 'scheduled' CHECK (status IN ('scheduled', 'sent', 'awaiting_template_approval', 'awaiting_webhook_config', 'failed', 'cancelled')),
  attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  last_error text,
  sent_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS scheduled_followups_due_idx ON public.scheduled_followups (status, scheduled_for);
CREATE INDEX IF NOT EXISTS scheduled_followups_owner_idx ON public.scheduled_followups (owner_id, scheduled_for);
CREATE INDEX IF NOT EXISTS scheduled_followups_commitment_idx ON public.scheduled_followups (commitment_id);

-- 4. Approval Workflows for Consequential Actions
CREATE TABLE IF NOT EXISTS public.approval_requests (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  action_type text NOT NULL CHECK (action_type IN ('send_email', 'reschedule_event', 'create_calendar_event', 'voice_call', 'crm_stage_change', 'send_whatsapp_template')),
  title text NOT NULL,
  summary text,
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'executed', 'failed')),
  result jsonb,
  error_message text,
  decided_at timestamptz,
  executed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS approval_requests_owner_status_idx ON public.approval_requests (owner_id, status, created_at DESC);

-- 5. Opportunity Intelligence
CREATE TABLE IF NOT EXISTS public.opportunities (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  title text NOT NULL,
  summary text,
  url text NOT NULL,
  source_provider text NOT NULL DEFAULT 'manual' CHECK (source_provider IN ('tavily', 'linkup', 'manual')),
  category text NOT NULL DEFAULT 'general' CHECK (category IN ('hackathon', 'grant', 'scholarship', 'job', 'internship', 'event', 'general')),
  deadline_at timestamptz,
  status text NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'saved', 'applied', 'dismissed')),
  relevance_score real,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS opportunities_owner_status_idx ON public.opportunities (owner_id, status, created_at DESC);

-- 6. Local Cache of Calendar Events (for conflict detection + UI)
CREATE TABLE IF NOT EXISTS public.calendar_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  external_event_id text,
  commitment_id uuid REFERENCES public.personal_commitments(id) ON DELETE SET NULL,
  title text NOT NULL,
  description text,
  start_at timestamptz NOT NULL,
  end_at timestamptz NOT NULL,
  timezone text NOT NULL DEFAULT 'Asia/Kolkata',
  meeting_link text,
  source text NOT NULL DEFAULT 'jarvis' CHECK (source IN ('google_calendar', 'jarvis', 'manual')),
  status text NOT NULL DEFAULT 'confirmed' CHECK (status IN ('confirmed', 'tentative', 'cancelled')),
  has_conflict boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CHECK (end_at > start_at)
);

CREATE INDEX IF NOT EXISTS calendar_events_owner_start_idx ON public.calendar_events (owner_id, start_at);
CREATE INDEX IF NOT EXISTS calendar_events_commitment_idx ON public.calendar_events (commitment_id);

-- 7. Gmail Drafts awaiting user approval
CREATE TABLE IF NOT EXISTS public.email_drafts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  external_draft_id text,
  external_message_id text,
  to_email text NOT NULL,
  subject text NOT NULL,
  body text NOT NULL,
  status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'awaiting_approval', 'sent', 'discarded', 'failed')),
  approval_id uuid REFERENCES public.approval_requests(id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS email_drafts_owner_created_idx ON public.email_drafts (owner_id, created_at DESC);
CREATE INDEX IF NOT EXISTS email_drafts_approval_idx ON public.email_drafts (approval_id);

-- 8. Safe user-visible Integration Status (NO secrets)
CREATE TABLE IF NOT EXISTS public.integration_status (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  provider text NOT NULL CHECK (provider IN ('google_calendar', 'gmail', 'kipps_whatsapp', 'kipps_voice', 'web_search')),
  connected boolean NOT NULL DEFAULT false,
  account_label text,
  scopes text[],
  last_checked_at timestamptz,
  last_error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (owner_id, provider)
);

CREATE INDEX IF NOT EXISTS integration_status_owner_idx ON public.integration_status (owner_id);

-- 9. SERVER-ONLY encrypted OAuth tokens (zero browser access)
CREATE TABLE IF NOT EXISTS public.oauth_connections (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  provider text NOT NULL CHECK (provider IN ('google')),
  google_email text,
  scopes text[] NOT NULL DEFAULT ARRAY[]::text[],
  access_token_encrypted text,
  refresh_token_encrypted text,
  expires_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (owner_id, provider)
);

-- Enable RLS on every new table
ALTER TABLE public.whatsapp_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.kipps_contacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.scheduled_followups ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.approval_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.opportunities ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.calendar_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.email_drafts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.integration_status ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.oauth_connections ENABLE ROW LEVEL SECURITY;

-- Revoke public/anon privileges everywhere
REVOKE ALL PRIVILEGES ON TABLE
  public.whatsapp_links,
  public.kipps_contacts,
  public.scheduled_followups,
  public.approval_requests,
  public.opportunities,
  public.calendar_events,
  public.email_drafts,
  public.integration_status,
  public.oauth_connections
FROM PUBLIC, anon;

-- Lock oauth_connections strictly to service_role (never browser authenticated role)
REVOKE ALL PRIVILEGES ON TABLE public.oauth_connections FROM authenticated;

-- Restrict WhatsApp linking, CRM sync, scheduled follow-ups, approvals, email drafts,
-- and integration status to SELECT-only for authenticated users; all mutations must
-- run through authorized backend operations (service_role).
GRANT SELECT ON TABLE public.whatsapp_links TO authenticated;
GRANT SELECT ON TABLE public.kipps_contacts TO authenticated;
GRANT SELECT ON TABLE public.scheduled_followups TO authenticated;
GRANT SELECT ON TABLE public.approval_requests TO authenticated;
GRANT SELECT ON TABLE public.email_drafts TO authenticated;
GRANT SELECT ON TABLE public.integration_status TO authenticated;

-- User-managed dashboard tables (scoped by RLS)
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.opportunities TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.calendar_events TO authenticated;

-- SELECT-only RLS policies for backend-owned operational tables
DO $$
DECLARE
  tbl text;
BEGIN
  FOREACH tbl IN ARRAY ARRAY[
    'whatsapp_links',
    'kipps_contacts',
    'scheduled_followups',
    'approval_requests',
    'email_drafts',
    'integration_status'
  ]
  LOOP
    EXECUTE format('DROP POLICY IF EXISTS "Users select own %I" ON public.%I', tbl, tbl);
    EXECUTE format('DROP POLICY IF EXISTS "Users insert own %I" ON public.%I', tbl, tbl);
    EXECUTE format('DROP POLICY IF EXISTS "Users update own %I" ON public.%I', tbl, tbl);
    EXECUTE format('DROP POLICY IF EXISTS "Users delete own %I" ON public.%I', tbl, tbl);
    EXECUTE format('CREATE POLICY "Users select own %I" ON public.%I FOR SELECT TO authenticated USING (owner_id = (select auth.uid()))', tbl, tbl);
  END LOOP;
END $$;

-- Full owner-scoped CRUD RLS policies for user-managed tables
DO $$
DECLARE
  tbl text;
BEGIN
  FOREACH tbl IN ARRAY ARRAY[
    'opportunities',
    'calendar_events'
  ]
  LOOP
    EXECUTE format('DROP POLICY IF EXISTS "Users select own %I" ON public.%I', tbl, tbl);
    EXECUTE format('CREATE POLICY "Users select own %I" ON public.%I FOR SELECT TO authenticated USING (owner_id = (select auth.uid()))', tbl, tbl);
    EXECUTE format('DROP POLICY IF EXISTS "Users insert own %I" ON public.%I', tbl, tbl);
    EXECUTE format('CREATE POLICY "Users insert own %I" ON public.%I FOR INSERT TO authenticated WITH CHECK (owner_id = (select auth.uid()))', tbl, tbl);
    EXECUTE format('DROP POLICY IF EXISTS "Users update own %I" ON public.%I', tbl, tbl);
    EXECUTE format('CREATE POLICY "Users update own %I" ON public.%I FOR UPDATE TO authenticated USING (owner_id = (select auth.uid())) WITH CHECK (owner_id = (select auth.uid()))', tbl, tbl);
    EXECUTE format('DROP POLICY IF EXISTS "Users delete own %I" ON public.%I', tbl, tbl);
    EXECUTE format('CREATE POLICY "Users delete own %I" ON public.%I FOR DELETE TO authenticated USING (owner_id = (select auth.uid()))', tbl, tbl);
  END LOOP;
END $$;

-- Enable Realtime replication safely for dashboard tables
DO $$
DECLARE
  tbl text;
BEGIN
  FOREACH tbl IN ARRAY ARRAY[
    'personal_commitments',
    'personal_goals',
    'personal_activity',
    'personal_notes',
    'whatsapp_links',
    'kipps_contacts',
    'scheduled_followups',
    'approval_requests',
    'opportunities',
    'calendar_events',
    'email_drafts',
    'integration_status'
  ]
  LOOP
    IF NOT EXISTS (
      SELECT 1 FROM pg_publication_tables
      WHERE pubname = 'supabase_realtime' AND schemaname = 'public' AND tablename = tbl
    ) THEN
      EXECUTE format('ALTER PUBLICATION supabase_realtime ADD TABLE public.%I', tbl);
    END IF;
  END LOOP;
END $$;
