/*
# Add personal intelligence data for Jarvis

1. New Tables
- `personal_commitments` stores the user's tasks, promises, deadlines, priorities, status, and completion time.
- `personal_goals` stores longer-term goals and progress percentages.
- `personal_activity` stores the user's timeline of planning, scheduling, and follow-up events.

2. Security
- Every table has row level security enabled.
- Every record is owned by the authenticated user through a database default using auth.uid().
- Anonymous and public table privileges are revoked.
- Authenticated users can access only their own records.
- Ownership columns and timestamps are not client-writable.
- Activity history is append-only from the browser.

3. Important Notes
- This migration is additive and does not modify or remove the existing support tables.
- The dashboard can calculate commitment counts, completion progress, and recent activity directly from these records.
- Future integrations can append activity without changing the core commitment and goal model.
*/

CREATE TABLE IF NOT EXISTS public.personal_commitments (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  title text NOT NULL,
  details text,
  status text NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'in_progress', 'completed', 'snoozed')),
  priority text NOT NULL DEFAULT 'normal' CHECK (priority IN ('low', 'normal', 'high')),
  due_at timestamptz,
  source text NOT NULL DEFAULT 'manual' CHECK (source IN ('manual', 'whatsapp', 'voice', 'screenshot', 'calendar', 'jarvis')),
  completed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.personal_goals (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  title text NOT NULL,
  details text,
  timeframe text NOT NULL DEFAULT 'this_month' CHECK (timeframe IN ('this_week', 'this_month', 'this_quarter', 'this_year')),
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'completed')),
  progress integer NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.personal_activity (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  category text NOT NULL CHECK (category IN ('commitment', 'calendar', 'goal', 'habit', 'conversation', 'automation', 'integration')),
  title text NOT NULL,
  details text,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS personal_commitments_owner_status_idx ON public.personal_commitments (owner_id, status);
CREATE INDEX IF NOT EXISTS personal_commitments_owner_due_idx ON public.personal_commitments (owner_id, due_at);
CREATE INDEX IF NOT EXISTS personal_goals_owner_status_idx ON public.personal_goals (owner_id, status);
CREATE INDEX IF NOT EXISTS personal_activity_owner_created_idx ON public.personal_activity (owner_id, created_at DESC);

ALTER TABLE public.personal_commitments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.personal_goals ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.personal_activity ENABLE ROW LEVEL SECURITY;

REVOKE ALL PRIVILEGES ON TABLE public.personal_commitments, public.personal_goals, public.personal_activity FROM PUBLIC, anon;
GRANT SELECT, DELETE ON public.personal_commitments TO authenticated;
GRANT SELECT, DELETE ON public.personal_goals TO authenticated;
GRANT SELECT, INSERT ON public.personal_activity TO authenticated;

REVOKE INSERT, UPDATE ON public.personal_commitments FROM authenticated;
GRANT INSERT (title, details, status, priority, due_at, source, completed_at) ON public.personal_commitments TO authenticated;
GRANT UPDATE (title, details, status, priority, due_at, source, completed_at) ON public.personal_commitments TO authenticated;

REVOKE INSERT, UPDATE ON public.personal_goals FROM authenticated;
GRANT INSERT (title, details, timeframe, status, progress) ON public.personal_goals TO authenticated;
GRANT UPDATE (title, details, timeframe, status, progress) ON public.personal_goals TO authenticated;

REVOKE INSERT ON public.personal_activity FROM authenticated;
GRANT INSERT (category, title, details) ON public.personal_activity TO authenticated;

DROP POLICY IF EXISTS "Users can view own commitments" ON public.personal_commitments;
CREATE POLICY "Users can view own commitments" ON public.personal_commitments FOR SELECT TO authenticated USING (owner_id = (select auth.uid()));
DROP POLICY IF EXISTS "Users can create own commitments" ON public.personal_commitments;
CREATE POLICY "Users can create own commitments" ON public.personal_commitments FOR INSERT TO authenticated WITH CHECK (owner_id = (select auth.uid()));
DROP POLICY IF EXISTS "Users can update own commitments" ON public.personal_commitments;
CREATE POLICY "Users can update own commitments" ON public.personal_commitments FOR UPDATE TO authenticated USING (owner_id = (select auth.uid())) WITH CHECK (owner_id = (select auth.uid()));
DROP POLICY IF EXISTS "Users can delete own commitments" ON public.personal_commitments;
CREATE POLICY "Users can delete own commitments" ON public.personal_commitments FOR DELETE TO authenticated USING (owner_id = (select auth.uid()));

DROP POLICY IF EXISTS "Users can view own goals" ON public.personal_goals;
CREATE POLICY "Users can view own goals" ON public.personal_goals FOR SELECT TO authenticated USING (owner_id = (select auth.uid()));
DROP POLICY IF EXISTS "Users can create own goals" ON public.personal_goals;
CREATE POLICY "Users can create own goals" ON public.personal_goals FOR INSERT TO authenticated WITH CHECK (owner_id = (select auth.uid()));
DROP POLICY IF EXISTS "Users can update own goals" ON public.personal_goals;
CREATE POLICY "Users can update own goals" ON public.personal_goals FOR UPDATE TO authenticated USING (owner_id = (select auth.uid())) WITH CHECK (owner_id = (select auth.uid()));
DROP POLICY IF EXISTS "Users can delete own goals" ON public.personal_goals;
CREATE POLICY "Users can delete own goals" ON public.personal_goals FOR DELETE TO authenticated USING (owner_id = (select auth.uid()));

DROP POLICY IF EXISTS "Users can view own activity" ON public.personal_activity;
CREATE POLICY "Users can view own activity" ON public.personal_activity FOR SELECT TO authenticated USING (owner_id = (select auth.uid()));
DROP POLICY IF EXISTS "Users can create own activity" ON public.personal_activity;
CREATE POLICY "Users can create own activity" ON public.personal_activity FOR INSERT TO authenticated WITH CHECK (owner_id = (select auth.uid()));
DROP POLICY IF EXISTS "Activity cannot be updated" ON public.personal_activity;
CREATE POLICY "Activity cannot be updated" ON public.personal_activity FOR UPDATE TO authenticated USING (false) WITH CHECK (false);
DROP POLICY IF EXISTS "Activity cannot be deleted" ON public.personal_activity;
CREATE POLICY "Activity cannot be deleted" ON public.personal_activity FOR DELETE TO authenticated USING (false);
