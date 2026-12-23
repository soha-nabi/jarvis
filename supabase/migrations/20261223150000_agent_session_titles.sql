-- User-owned conversation names for the authenticated JARVIS workspace.
ALTER TABLE public.agent_sessions
  ADD COLUMN IF NOT EXISTS title text NOT NULL DEFAULT 'New conversation';