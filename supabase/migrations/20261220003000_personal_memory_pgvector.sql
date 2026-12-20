/*
# Additive Migration (UNAPPLIED): Persistent Personal Memory & pgvector support

Extends `public.personal_notes` with structured memory metadata and optional
pgvector embedding storage while preserving all existing Second Brain rows and RLS.

Do NOT apply without explicit approval.
*/

CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE public.personal_notes
  ADD COLUMN IF NOT EXISTS memory_category text NOT NULL DEFAULT 'fact'
    CHECK (memory_category IN ('long_term', 'conversation_context', 'preference', 'goal', 'fact', 'episodic')),
  ADD COLUMN IF NOT EXISTS importance real NOT NULL DEFAULT 0.6
    CHECK (importance >= 0.0 AND importance <= 1.0),
  ADD COLUMN IF NOT EXISTS sensitivity text NOT NULL DEFAULT 'standard'
    CHECK (sensitivity IN ('standard', 'sensitive')),
  ADD COLUMN IF NOT EXISTS status text NOT NULL DEFAULT 'active'
    CHECK (status IN ('active', 'superseded', 'deleted')),
  ADD COLUMN IF NOT EXISTS superseded_by uuid REFERENCES public.personal_notes(id) ON DELETE SET NULL,
  ADD COLUMN IF NOT EXISTS embedding vector(768);

ALTER TABLE public.personal_notes
  DROP CONSTRAINT IF EXISTS personal_notes_no_self_supersede;
ALTER TABLE public.personal_notes
  ADD CONSTRAINT personal_notes_no_self_supersede
  CHECK (superseded_by IS NULL OR superseded_by <> id);

CREATE INDEX IF NOT EXISTS personal_notes_owner_status_idx
  ON public.personal_notes (owner_id, status, created_at DESC);

CREATE INDEX IF NOT EXISTS personal_notes_embedding_hnsw_idx
  ON public.personal_notes USING hnsw (embedding vector_cosine_ops);

GRANT INSERT (memory_category, importance, sensitivity, status, superseded_by)
  ON public.personal_notes TO authenticated;
GRANT UPDATE (memory_category, importance, sensitivity, status, superseded_by)
  ON public.personal_notes TO authenticated;
