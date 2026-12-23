/*
# Persistent agent conversations

The orchestrator kept sessions and executions in a Python dict on the backend
process, so a dashboard refresh or a backend restart lost the whole
conversation. This migration adds the two tables the backend needs to persist
them, owner-scoped with the same RLS pattern as the rest of the schema.

- public.agent_sessions   one row per conversation, messages kept as jsonb
- public.agent_executions one row per orchestration run (plan + outcomes)

Both are additive: no existing table or row is touched.
*/

CREATE TABLE IF NOT EXISTS public.agent_sessions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  timezone text NOT NULL DEFAULT 'Asia/Kolkata',
  messages jsonb NOT NULL DEFAULT '[]'::jsonb,
  last_execution_id uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.agent_executions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  session_id uuid NOT NULL REFERENCES public.agent_sessions(id) ON DELETE CASCADE,
  status text NOT NULL,
  plan jsonb NOT NULL DEFAULT '{}'::jsonb,
  outcomes jsonb NOT NULL DEFAULT '[]'::jsonb,
  pending_approval_ids uuid[] NOT NULL DEFAULT '{}',
  reply text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS agent_sessions_owner_updated_idx
  ON public.agent_sessions (owner_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS agent_executions_owner_created_idx
  ON public.agent_executions (owner_id, created_at DESC);
CREATE INDEX IF NOT EXISTS agent_executions_session_idx
  ON public.agent_executions (session_id);

ALTER TABLE public.agent_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.agent_executions ENABLE ROW LEVEL SECURITY;

REVOKE ALL PRIVILEGES ON TABLE public.agent_sessions, public.agent_executions FROM PUBLIC, anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.agent_sessions TO authenticated;
GRANT SELECT, INSERT ON public.agent_executions TO authenticated;

DROP POLICY IF EXISTS agent_sessions_owner_all ON public.agent_sessions;
CREATE POLICY agent_sessions_owner_all ON public.agent_sessions
  FOR ALL TO authenticated
  USING (owner_id = auth.uid())
  WITH CHECK (owner_id = auth.uid());

DROP POLICY IF EXISTS agent_executions_owner_select ON public.agent_executions;
CREATE POLICY agent_executions_owner_select ON public.agent_executions
  FOR SELECT TO authenticated
  USING (owner_id = auth.uid());

DROP POLICY IF EXISTS agent_executions_owner_insert ON public.agent_executions;
CREATE POLICY agent_executions_owner_insert ON public.agent_executions
  FOR INSERT TO authenticated
  WITH CHECK (owner_id = auth.uid());
