/*
# Create the Jarvis support workspace schema

1. New Tables
- \[workspaces]\u001b[0m stores each brand workspace and its authenticated owner.
- \[conversations]\u001b[0m stores customer support threads coming from WhatsApp.
- \[messages]\u001b[0m stores customer, Jarvis, human, and system messages in each thread.
- \[payment_checks]\u001b[0m stores the order and payment verification trail for payment complaints.
- \[support_cases]\u001b[0m stores escalated case files with findings, actions tried, and next steps.
- \[audit_events]\u001b[0m stores the append-only activity history for each support workflow.

2. Security
- Every table has row level security enabled.
- Authenticated users can access only records belonging to workspaces they own.
- Every table has separate SELECT, INSERT, UPDATE, and DELETE policies.
- Audit events are readable and appendable by workspace owners, but cannot be edited or deleted through the browser.
- Data API grants are limited to authenticated users and only the operations used by the app.

3. Important Notes
- All ownership is derived from auth.uid() and never from browser-supplied identity fields.
- Child records verify both their workspace and their parent conversation before access is allowed.
- UUID identifiers avoid exposing sequential record counts.
- This schema is ready for WhatsApp ingestion, transaction verification, escalation, and human review flows.
*/

CREATE TABLE IF NOT EXISTS public.workspaces (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  name text NOT NULL DEFAULT 'My Jarvis workspace',
  brand_name text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.conversations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id uuid NOT NULL REFERENCES public.workspaces(id) ON DELETE CASCADE,
  customer_name text NOT NULL,
  customer_phone text,
  channel text NOT NULL DEFAULT 'whatsapp' CHECK (channel IN ('whatsapp')),
  language text NOT NULL DEFAULT 'en',
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'escalated')),
  last_message_at timestamptz NOT NULL DEFAULT now(),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.messages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  conversation_id uuid NOT NULL REFERENCES public.conversations(id) ON DELETE CASCADE,
  workspace_id uuid NOT NULL REFERENCES public.workspaces(id) ON DELETE CASCADE,
  sender_type text NOT NULL CHECK (sender_type IN ('customer', 'jarvis', 'human', 'system')),
  message_type text NOT NULL DEFAULT 'text' CHECK (message_type IN ('text', 'voice')),
  body text NOT NULL,
  language text,
  external_id text,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.payment_checks (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  conversation_id uuid NOT NULL REFERENCES public.conversations(id) ON DELETE CASCADE,
  workspace_id uuid NOT NULL REFERENCES public.workspaces(id) ON DELETE CASCADE,
  order_reference text,
  gateway_reference text,
  amount_cents bigint,
  currency text NOT NULL DEFAULT 'INR',
  order_status text NOT NULL DEFAULT 'unknown' CHECK (order_status IN ('unknown', 'pending', 'paid', 'failed', 'cancelled', 'fulfilled')),
  payment_status text NOT NULL DEFAULT 'unknown' CHECK (payment_status IN ('unknown', 'pending', 'authorized', 'captured', 'failed', 'refunded')),
  outcome text NOT NULL DEFAULT 'pending' CHECK (outcome IN ('pending', 'resolved', 'needs_human', 'not_found')),
  checked_at timestamptz NOT NULL DEFAULT now(),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.support_cases (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  conversation_id uuid NOT NULL REFERENCES public.conversations(id) ON DELETE CASCADE,
  workspace_id uuid NOT NULL REFERENCES public.workspaces(id) ON DELETE CASCADE,
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'in_review', 'resolved')),
  customer_statement text NOT NULL,
  checks_performed jsonb NOT NULL DEFAULT '[]'::jsonb,
  findings text,
  actions_tried text,
  recommended_next_step text,
  escalated_at timestamptz NOT NULL DEFAULT now(),
  resolved_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.audit_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id uuid NOT NULL REFERENCES public.workspaces(id) ON DELETE CASCADE,
  conversation_id uuid REFERENCES public.conversations(id) ON DELETE SET NULL,
  case_id uuid REFERENCES public.support_cases(id) ON DELETE SET NULL,
  actor_type text NOT NULL CHECK (actor_type IN ('customer', 'jarvis', 'human', 'system')),
  event_type text NOT NULL,
  details jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS conversations_workspace_status_idx ON public.conversations (workspace_id, status);
CREATE INDEX IF NOT EXISTS conversations_workspace_last_message_idx ON public.conversations (workspace_id, last_message_at DESC);
CREATE INDEX IF NOT EXISTS messages_conversation_created_idx ON public.messages (conversation_id, created_at);
CREATE INDEX IF NOT EXISTS payment_checks_conversation_created_idx ON public.payment_checks (conversation_id, created_at DESC);
CREATE INDEX IF NOT EXISTS support_cases_workspace_status_idx ON public.support_cases (workspace_id, status);
CREATE INDEX IF NOT EXISTS audit_events_workspace_created_idx ON public.audit_events (workspace_id, created_at DESC);

ALTER TABLE public.workspaces ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.payment_checks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.support_cases ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_events ENABLE ROW LEVEL SECURITY;

GRANT SELECT, INSERT, UPDATE, DELETE ON public.workspaces TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.conversations TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.messages TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.payment_checks TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.support_cases TO authenticated;
GRANT SELECT, INSERT ON public.audit_events TO authenticated;

DROP POLICY IF EXISTS "Owners can view workspaces" ON public.workspaces;
CREATE POLICY "Owners can view workspaces" ON public.workspaces FOR SELECT TO authenticated USING (auth.uid() = owner_id);
DROP POLICY IF EXISTS "Users can create own workspaces" ON public.workspaces;
CREATE POLICY "Users can create own workspaces" ON public.workspaces FOR INSERT TO authenticated WITH CHECK (auth.uid() = owner_id);
DROP POLICY IF EXISTS "Owners can update workspaces" ON public.workspaces;
CREATE POLICY "Owners can update workspaces" ON public.workspaces FOR UPDATE TO authenticated USING (auth.uid() = owner_id) WITH CHECK (auth.uid() = owner_id);
DROP POLICY IF EXISTS "Owners can delete workspaces" ON public.workspaces;
CREATE POLICY "Owners can delete workspaces" ON public.workspaces FOR DELETE TO authenticated USING (auth.uid() = owner_id);

DROP POLICY IF EXISTS "Owners can view conversations" ON public.conversations;
CREATE POLICY "Owners can view conversations" ON public.conversations FOR SELECT TO authenticated USING (EXISTS (SELECT 1 FROM public.workspaces w WHERE w.id = conversations.workspace_id AND w.owner_id = auth.uid()));
DROP POLICY IF EXISTS "Owners can create conversations" ON public.conversations;
CREATE POLICY "Owners can create conversations" ON public.conversations FOR INSERT TO authenticated WITH CHECK (EXISTS (SELECT 1 FROM public.workspaces w WHERE w.id = conversations.workspace_id AND w.owner_id = auth.uid()));
DROP POLICY IF EXISTS "Owners can update conversations" ON public.conversations;
CREATE POLICY "Owners can update conversations" ON public.conversations FOR UPDATE TO authenticated USING (EXISTS (SELECT 1 FROM public.workspaces w WHERE w.id = conversations.workspace_id AND w.owner_id = auth.uid())) WITH CHECK (EXISTS (SELECT 1 FROM public.workspaces w WHERE w.id = conversations.workspace_id AND w.owner_id = auth.uid()));
DROP POLICY IF EXISTS "Owners can delete conversations" ON public.conversations;
CREATE POLICY "Owners can delete conversations" ON public.conversations FOR DELETE TO authenticated USING (EXISTS (SELECT 1 FROM public.workspaces w WHERE w.id = conversations.workspace_id AND w.owner_id = auth.uid()));

DROP POLICY IF EXISTS "Owners can view messages" ON public.messages;
CREATE POLICY "Owners can view messages" ON public.messages FOR SELECT TO authenticated USING (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = messages.conversation_id AND c.workspace_id = messages.workspace_id AND w.owner_id = auth.uid()));
DROP POLICY IF EXISTS "Owners can create messages" ON public.messages;
CREATE POLICY "Owners can create messages" ON public.messages FOR INSERT TO authenticated WITH CHECK (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = messages.conversation_id AND c.workspace_id = messages.workspace_id AND w.owner_id = auth.uid()));
DROP POLICY IF EXISTS "Owners can update messages" ON public.messages;
CREATE POLICY "Owners can update messages" ON public.messages FOR UPDATE TO authenticated USING (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = messages.conversation_id AND c.workspace_id = messages.workspace_id AND w.owner_id = auth.uid())) WITH CHECK (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = messages.conversation_id AND c.workspace_id = messages.workspace_id AND w.owner_id = auth.uid()));
DROP POLICY IF EXISTS "Owners can delete messages" ON public.messages;
CREATE POLICY "Owners can delete messages" ON public.messages FOR DELETE TO authenticated USING (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = messages.conversation_id AND c.workspace_id = messages.workspace_id AND w.owner_id = auth.uid()));

DROP POLICY IF EXISTS "Owners can view payment checks" ON public.payment_checks;
CREATE POLICY "Owners can view payment checks" ON public.payment_checks FOR SELECT TO authenticated USING (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = payment_checks.conversation_id AND c.workspace_id = payment_checks.workspace_id AND w.owner_id = auth.uid()));
DROP POLICY IF EXISTS "Owners can create payment checks" ON public.payment_checks;
CREATE POLICY "Owners can create payment checks" ON public.payment_checks FOR INSERT TO authenticated WITH CHECK (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = payment_checks.conversation_id AND c.workspace_id = payment_checks.workspace_id AND w.owner_id = auth.uid()));
DROP POLICY IF EXISTS "Owners can update payment checks" ON public.payment_checks;
CREATE POLICY "Owners can update payment checks" ON public.payment_checks FOR UPDATE TO authenticated USING (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = payment_checks.conversation_id AND c.workspace_id = payment_checks.workspace_id AND w.owner_id = auth.uid())) WITH CHECK (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = payment_checks.conversation_id AND c.workspace_id = payment_checks.workspace_id AND w.owner_id = auth.uid()));
DROP POLICY IF EXISTS "Owners can delete payment checks" ON public.payment_checks;
CREATE POLICY "Owners can delete payment checks" ON public.payment_checks FOR DELETE TO authenticated USING (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = payment_checks.conversation_id AND c.workspace_id = payment_checks.workspace_id AND w.owner_id = auth.uid()));

DROP POLICY IF EXISTS "Owners can view support cases" ON public.support_cases;
CREATE POLICY "Owners can view support cases" ON public.support_cases FOR SELECT TO authenticated USING (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = support_cases.conversation_id AND c.workspace_id = support_cases.workspace_id AND w.owner_id = auth.uid()));
DROP POLICY IF EXISTS "Owners can create support cases" ON public.support_cases;
CREATE POLICY "Owners can create support cases" ON public.support_cases FOR INSERT TO authenticated WITH CHECK (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = support_cases.conversation_id AND c.workspace_id = support_cases.workspace_id AND w.owner_id = auth.uid()));
DROP POLICY IF EXISTS "Owners can update support cases" ON public.support_cases;
CREATE POLICY "Owners can update support cases" ON public.support_cases FOR UPDATE TO authenticated USING (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = support_cases.conversation_id AND c.workspace_id = support_cases.workspace_id AND w.owner_id = auth.uid())) WITH CHECK (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = support_cases.conversation_id AND c.workspace_id = support_cases.workspace_id AND w.owner_id = auth.uid()));
DROP POLICY IF EXISTS "Owners can delete support cases" ON public.support_cases;
CREATE POLICY "Owners can delete support cases" ON public.support_cases FOR DELETE TO authenticated USING (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = support_cases.conversation_id AND c.workspace_id = support_cases.workspace_id AND w.owner_id = auth.uid()));

DROP POLICY IF EXISTS "Owners can view audit events" ON public.audit_events;
CREATE POLICY "Owners can view audit events" ON public.audit_events FOR SELECT TO authenticated USING (EXISTS (SELECT 1 FROM public.workspaces w WHERE w.id = audit_events.workspace_id AND w.owner_id = auth.uid()));
DROP POLICY IF EXISTS "Owners can create audit events" ON public.audit_events;
CREATE POLICY "Owners can create audit events" ON public.audit_events FOR INSERT TO authenticated WITH CHECK (EXISTS (SELECT 1 FROM public.workspaces w WHERE w.id = audit_events.workspace_id AND w.owner_id = auth.uid()));
DROP POLICY IF EXISTS "Audit events cannot be updated" ON public.audit_events;
CREATE POLICY "Audit events cannot be updated" ON public.audit_events FOR UPDATE TO authenticated USING (false) WITH CHECK (false);
DROP POLICY IF EXISTS "Audit events cannot be deleted" ON public.audit_events;
CREATE POLICY "Audit events cannot be deleted" ON public.audit_events FOR DELETE TO authenticated USING (false);
