/*
# Add personal notes (Second Brain) for Jarvis

1. New Tables
- `personal_notes` stores captured ideas, promises, voice-note takeaways, screenshots, and context for Second Brain.

2. Security
- RLS enabled; rows scoped to `(select auth.uid()) = owner_id`.
- Anonymous/public privileges revoked; column-level insert/update grants omit `id`, `owner_id`, and timestamps.
*/

CREATE TABLE IF NOT EXISTS public.personal_notes (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  title text NOT NULL,
  content text NOT NULL,
  note_type text NOT NULL DEFAULT 'idea' CHECK (note_type IN ('idea', 'promise', 'voice', 'screenshot', 'context')),
  converted_commitment_id uuid REFERENCES public.personal_commitments(id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS personal_notes_owner_created_idx ON public.personal_notes (owner_id, created_at DESC);
CREATE INDEX IF NOT EXISTS personal_notes_converted_commitment_idx ON public.personal_notes (converted_commitment_id);

ALTER TABLE public.personal_notes ENABLE ROW LEVEL SECURITY;

REVOKE ALL PRIVILEGES ON TABLE public.personal_notes FROM PUBLIC, anon;
GRANT SELECT, DELETE ON public.personal_notes TO authenticated;
REVOKE INSERT, UPDATE ON public.personal_notes FROM authenticated;
GRANT INSERT (title, content, note_type, converted_commitment_id) ON public.personal_notes TO authenticated;
GRANT UPDATE (title, content, note_type, converted_commitment_id) ON public.personal_notes TO authenticated;

DROP POLICY IF EXISTS "Users can view own notes" ON public.personal_notes;
CREATE POLICY "Users can view own notes" ON public.personal_notes FOR SELECT TO authenticated USING (owner_id = (select auth.uid()));
DROP POLICY IF EXISTS "Users can create own notes" ON public.personal_notes;
CREATE POLICY "Users can create own notes" ON public.personal_notes FOR INSERT TO authenticated WITH CHECK (owner_id = (select auth.uid()));
DROP POLICY IF EXISTS "Users can update own notes" ON public.personal_notes;
CREATE POLICY "Users can update own notes" ON public.personal_notes FOR UPDATE TO authenticated USING (owner_id = (select auth.uid())) WITH CHECK (owner_id = (select auth.uid()));
DROP POLICY IF EXISTS "Users can delete own notes" ON public.personal_notes;
CREATE POLICY "Users can delete own notes" ON public.personal_notes FOR DELETE TO authenticated USING (owner_id = (select auth.uid()));
