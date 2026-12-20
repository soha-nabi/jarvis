import type { User } from '@supabase/supabase-js';
import { buildKippsWhatsAppUrl } from '@/lib/kippsWhatsApp';
import { supabase } from '@/lib/supabase';

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL as string | undefined
)
  ?.trim()
  .replace(/\/+$/, '');

async function callBackendTasksApi<T>(
  path: string,
  init: RequestInit
): Promise<T | null> {
  if (!API_BASE_URL) return null;
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session?.access_token) return null;

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${session.access_token}`,
      ...(init.headers ?? {}),
    },
  });

  if (!response.ok) {
    let message = `Backend request failed (${response.status})`;
    try {
      const errBody = (await response.json()) as {
        error?: { message?: string };
        detail?: string;
      };
      message = errBody.error?.message ?? errBody.detail ?? message;
    } catch {
      // Keep default status message when body is not JSON.
    }
    throw new Error(message);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export type CommitmentStatus = 'planned' | 'in_progress' | 'completed' | 'snoozed';
export type CommitmentPriority = 'low' | 'normal' | 'high';
export type CommitmentSource = 'manual' | 'whatsapp' | 'voice' | 'screenshot' | 'calendar' | 'jarvis';

export type Commitment = {
  id: string;
  title: string;
  details: string | null;
  status: CommitmentStatus;
  priority: CommitmentPriority;
  due_at: string | null;
  source: CommitmentSource;
  completed_at: string | null;
  created_at: string;
};

export type GoalTimeframe = 'this_week' | 'this_month' | 'this_quarter' | 'this_year';
export type GoalStatus = 'active' | 'paused' | 'completed';

export type Goal = {
  id: string;
  title: string;
  details: string | null;
  timeframe: GoalTimeframe;
  status: GoalStatus;
  progress: number;
  created_at: string;
};

export type ActivityCategory =
  | 'commitment'
  | 'calendar'
  | 'goal'
  | 'habit'
  | 'conversation'
  | 'automation'
  | 'integration';

export type Activity = {
  id: string;
  category: ActivityCategory;
  title: string;
  details: string | null;
  created_at: string;
};

export type NoteType = 'idea' | 'promise' | 'voice' | 'screenshot' | 'context';

export type PersonalNote = {
  id: string;
  title: string;
  content: string;
  note_type: NoteType;
  converted_commitment_id: string | null;
  created_at: string;
};

export type PersonalWorkspaceState = {
  commitments: Commitment[];
  goals: Goal[];
  activities: Activity[];
  notes: PersonalNote[];
};

export function getKippsWhatsAppUrl(): string {
  return buildKippsWhatsAppUrl();
}

export function getUserGreetingName(user: User): string {
  const fullName = user.user_metadata?.full_name;
  if (typeof fullName === 'string' && fullName.trim()) {
    return fullName.trim().split(/\s+/)[0];
  }
  const emailPrefix = user.email?.split('@')[0]?.trim();
  if (!emailPrefix) return 'there';
  const clean = emailPrefix.split(/[._-]+/).filter(Boolean)[0] ?? emailPrefix;
  return clean.charAt(0).toUpperCase() + clean.slice(1);
}

export function getUserInitials(user: User): string {
  const fullName = user.user_metadata?.full_name;
  const label =
    (typeof fullName === 'string' && fullName.trim()) || user.email || 'JS';
  const parts = label.replace(/@.*/, '').split(/[\s._-]+/).filter(Boolean);
  if (parts.length >= 2) {
    return (parts[0][0] + parts[1][0]).toUpperCase();
  }
  return label.slice(0, 2).toUpperCase();
}

export async function loadPersonalWorkspaceData(): Promise<PersonalWorkspaceState> {
  const [commitmentsRes, goalsRes, activityRes, notesRes] = await Promise.all([
    supabase
      .from('personal_commitments')
      .select('id, title, details, status, priority, due_at, source, completed_at, created_at')
      .order('due_at', { ascending: true, nullsFirst: false })
      .order('created_at', { ascending: false }),
    supabase
      .from('personal_goals')
      .select('id, title, details, timeframe, status, progress, created_at')
      .order('created_at', { ascending: false }),
    supabase
      .from('personal_activity')
      .select('id, category, title, details, created_at')
      .order('created_at', { ascending: false })
      .limit(50),
    supabase
      .from('personal_notes')
      .select('id, title, content, note_type, converted_commitment_id, created_at')
      .order('created_at', { ascending: false }),
  ]);

  const firstError =
    commitmentsRes.error ?? goalsRes.error ?? activityRes.error ?? notesRes.error;
  if (firstError) {
    throw new Error(firstError.message);
  }

  return {
    commitments: (commitmentsRes.data ?? []) as Commitment[],
    goals: (goalsRes.data ?? []) as Goal[],
    activities: (activityRes.data ?? []) as Activity[],
    notes: (notesRes.data ?? []) as PersonalNote[],
  };
}

export async function logPersonalActivity(
  category: ActivityCategory,
  title: string,
  details?: string | null
): Promise<void> {
  const { error } = await supabase.from('personal_activity').insert({
    category,
    title,
    details: details ?? null,
  });
  if (error) {
    throw new Error(error.message);
  }
}

export async function createPersonalCommitment(input: {
  title: string;
  details?: string | null;
  priority?: CommitmentPriority;
  due_at?: string | null;
  source?: CommitmentSource;
}): Promise<Commitment> {
  const apiResult = await callBackendTasksApi<Commitment>('/api/v1/tasks', {
    method: 'POST',
    body: JSON.stringify({
      title: input.title,
      details: input.details ?? null,
      status: 'planned',
      priority: input.priority ?? 'normal',
      due_at: input.due_at ?? null,
      source: input.source ?? 'manual',
    }),
  });

  if (apiResult) {
    await logPersonalActivity(
      'commitment',
      `Added commitment: ${input.title}`,
      input.due_at ? 'Scheduled with deadline' : 'Added to personal queue'
    );
    return apiResult;
  }

  const { data, error } = await supabase
    .from('personal_commitments')
    .insert({
      title: input.title,
      details: input.details ?? null,
      status: 'planned',
      priority: input.priority ?? 'normal',
      due_at: input.due_at ?? null,
      source: input.source ?? 'manual',
    })
    .select('id, title, details, status, priority, due_at, source, completed_at, created_at')
    .single();

  if (error || !data) {
    throw new Error(error?.message ?? 'Could not save commitment.');
  }

  await logPersonalActivity(
    'commitment',
    `Added commitment: ${input.title}`,
    input.due_at ? 'Scheduled with deadline' : 'Added to personal queue'
  );

  return data as Commitment;
}

export async function updatePersonalCommitment(
  commitmentId: string,
  patch: Partial<{
    status: CommitmentStatus;
    priority: CommitmentPriority;
    due_at: string | null;
    completed_at: string | null;
  }>,
  activityTitle: string,
  activityCategory: ActivityCategory = 'commitment'
): Promise<void> {
  const isPureComplete =
    patch.status === 'completed' &&
    patch.priority === undefined &&
    patch.due_at === undefined;
  const apiPath = isPureComplete
    ? `/api/v1/tasks/${commitmentId}/complete`
    : `/api/v1/tasks/${commitmentId}`;
  const apiMethod = isPureComplete ? 'POST' : 'PATCH';
  const apiBody = isPureComplete
    ? JSON.stringify({ completed_at: patch.completed_at ?? null })
    : JSON.stringify(patch);

  const apiResult = await callBackendTasksApi<Commitment>(apiPath, {
    method: apiMethod,
    body: apiBody,
  });

  if (apiResult) {
    await logPersonalActivity(activityCategory, activityTitle);
    return;
  }

  const { error } = await supabase
    .from('personal_commitments')
    .update(patch)
    .eq('id', commitmentId);

  if (error) {
    throw new Error(error.message);
  }

  await logPersonalActivity(activityCategory, activityTitle);
}

export async function deletePersonalCommitment(
  commitmentId: string,
  title: string
): Promise<void> {
  if (API_BASE_URL) {
    const apiResult = await callBackendTasksApi<void>(
      `/api/v1/tasks/${commitmentId}`,
      { method: 'DELETE' }
    );
    if (apiResult === undefined) {
      await logPersonalActivity('commitment', `Removed commitment: ${title}`);
      return;
    }
  }

  const { error } = await supabase
    .from('personal_commitments')
    .delete()
    .eq('id', commitmentId);

  if (error) {
    throw new Error(error.message);
  }

  await logPersonalActivity('commitment', `Removed commitment: ${title}`);
}

export async function createPersonalGoal(input: {
  title: string;
  details?: string | null;
  timeframe?: GoalTimeframe;
}): Promise<void> {
  const { error } = await supabase.from('personal_goals').insert({
    title: input.title,
    details: input.details ?? null,
    timeframe: input.timeframe ?? 'this_month',
    status: 'active',
    progress: 0,
  });

  if (error) {
    throw new Error(error.message);
  }

  await logPersonalActivity('goal', `Created goal: ${input.title}`);
}

export async function updatePersonalGoal(
  goalId: string,
  patch: Partial<{ progress: number; status: GoalStatus }>,
  activityTitle: string
): Promise<void> {
  const { error } = await supabase
    .from('personal_goals')
    .update(patch)
    .eq('id', goalId);

  if (error) {
    throw new Error(error.message);
  }

  await logPersonalActivity('goal', activityTitle);
}

export async function deletePersonalGoal(goalId: string, title: string): Promise<void> {
  const { error } = await supabase.from('personal_goals').delete().eq('id', goalId);
  if (error) {
    throw new Error(error.message);
  }
  await logPersonalActivity('goal', `Removed goal: ${title}`);
}

export async function createPersonalNote(input: {
  title: string;
  content: string;
  note_type: NoteType;
}): Promise<void> {
  const apiResult = await callBackendTasksApi<{ id: string }>('/api/v1/memory', {
    method: 'POST',
    body: JSON.stringify({
      title: input.title,
      content: input.content,
      note_type: input.note_type,
      memory_category:
        input.note_type === 'promise'
          ? 'long_term'
          : input.note_type === 'voice' || input.note_type === 'screenshot'
            ? 'episodic'
            : input.note_type === 'idea'
              ? 'fact'
              : 'conversation_context',
    }),
  });

  if (apiResult) {
    await logPersonalActivity(
      input.note_type === 'voice' || input.note_type === 'screenshot' ? 'conversation' : 'habit',
      `Saved to Second Brain: ${input.title}`
    );
    return;
  }

  const { error } = await supabase.from('personal_notes').insert({
    title: input.title,
    content: input.content,
    note_type: input.note_type,
  });

  if (error) {
    throw new Error(error.message);
  }

  await logPersonalActivity(
    input.note_type === 'voice' || input.note_type === 'screenshot' ? 'conversation' : 'habit',
    `Saved to Second Brain: ${input.title}`
  );
}

export async function promoteNoteToCommitment(note: PersonalNote): Promise<void> {
  const commitment = await createPersonalCommitment({
    title: note.title,
    details: note.content,
    priority: note.note_type === 'promise' ? 'high' : 'normal',
    source:
      note.note_type === 'voice'
        ? 'voice'
        : note.note_type === 'screenshot'
          ? 'screenshot'
          : 'jarvis',
  });

  const { error } = await supabase
    .from('personal_notes')
    .update({ converted_commitment_id: commitment.id })
    .eq('id', note.id);

  if (error) {
    throw new Error(error.message);
  }
}

export async function deletePersonalNote(noteId: string): Promise<void> {
  if (API_BASE_URL) {
    const apiResult = await callBackendTasksApi<void>(
      `/api/v1/memory/${noteId}`,
      { method: 'DELETE' }
    );
    if (apiResult === undefined) {
      return;
    }
  }

  const { error } = await supabase.from('personal_notes').delete().eq('id', noteId);
  if (error) {
    throw new Error(error.message);
  }
}

export async function seedStarterPersonalData(): Promise<void> {
  const now = Date.now();
  const inHours = (hours: number) => new Date(now + hours * 3_600_000).toISOString();

  const { data: createdCommitments, error: commitError } = await supabase
    .from('personal_commitments')
    .insert([
      {
        title: 'Prepare architecture notes for Monday interview',
        details: 'Review system design examples and summarize 3 recent wins.',
        status: 'in_progress',
        priority: 'high',
        due_at: inHours(36),
        source: 'whatsapp',
      },
      {
        title: 'Submit Sunday project deliverable before 8 PM',
        details: 'Final QA pass and send summary link.',
        status: 'planned',
        priority: 'high',
        due_at: inHours(24),
        source: 'calendar',
      },
      {
        title: 'Reply to investor intro from Riya',
        details: 'Promised in WhatsApp voice note earlier today.',
        status: 'snoozed',
        priority: 'normal',
        due_at: inHours(12),
        source: 'voice',
      },
      {
        title: 'Send revised proposal PDF',
        details: 'Completed and shared ahead of Friday review.',
        status: 'completed',
        priority: 'normal',
        due_at: inHours(-12),
        source: 'manual',
        completed_at: new Date(now - 6 * 3_600_000).toISOString(),
      },
    ])
    .select('id');

  if (commitError) {
    throw new Error(commitError.message);
  }

  const { error: goalError } = await supabase.from('personal_goals').insert([
    {
      title: 'Ship weekly focus sprint without weekend spillover',
      details: 'Protect two deep-work blocks every weekday morning.',
      timeframe: 'this_week',
      status: 'active',
      progress: 65,
    },
    {
      title: 'Close 3 high-priority career & product milestones',
      details: 'Keep promises visible until completed.',
      timeframe: 'this_month',
      status: 'active',
      progress: 45,
    },
  ]);

  if (goalError) {
    throw new Error(goalError.message);
  }

  const { error: noteError } = await supabase.from('personal_notes').insert([
    {
      title: 'Sunday deadline checklist from screenshot',
      content: 'Export clean metrics, double-check mobile layout, and send recap note.',
      note_type: 'screenshot',
      converted_commitment_id: createdCommitments?.[1]?.id ?? null,
    },
    {
      title: 'Morning voice note idea: weekly reset ritual',
      content: 'Every Friday at 5 PM, review snoozed items and lock top 3 priorities for Monday.',
      note_type: 'voice',
    },
  ]);

  if (noteError) {
    throw new Error(noteError.message);
  }

  const { error: activityError } = await supabase.from('personal_activity').insert([
    {
      category: 'calendar',
      title: 'Organized upcoming interview & Sunday deadline',
      details: 'Created prioritized time blocks from WhatsApp brain dump',
    },
    {
      category: 'automation',
      title: 'Queued follow-up for snoozed reply to Riya',
      details: 'Will prompt for a new 20-minute window',
    },
    {
      category: 'commitment',
      title: 'Completed: Send revised proposal PDF',
      details: 'Marked finished ahead of Friday cutoff',
    },
  ]);

  if (activityError) {
    throw new Error(activityError.message);
  }
}
