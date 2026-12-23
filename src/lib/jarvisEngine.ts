import { supabase } from '@/lib/supabase';

export type WhatsappLink = {
  id: string;
  phone_e164: string | null;
  display_name: string | null;
  verification_code: string | null;
  code_expires_at: string | null;
  status: 'pending' | 'verified' | 'revoked';
  verified_at: string | null;
  last_inbound_at: string | null;
};

export type KippsContactStage =
  | 'new'
  | 'onboarded'
  | 'active'
  | 'follow_up_due'
  | 'needs_attention'
  | 'completed'
  | 'inactive';

export type KippsContact = {
  id: string;
  phone_e164: string;
  first_name: string | null;
  last_name: string | null;
  email: string | null;
  stage: KippsContactStage;
  tags: string[];
  custom_fields: Record<string, unknown>;
  last_synced_at: string | null;
  last_sync_status: 'pending' | 'synced' | 'failed' | 'unconfigured';
  last_sync_error: string | null;
};

export type KippsTemplateName =
  | 'jarvis_commitment_reminder'
  | 'jarvis_completion_check'
  | 'jarvis_daily_agenda';

export type ScheduledFollowup = {
  id: string;
  commitment_id: string | null;
  template_name: KippsTemplateName;
  template_approval_status: 'pending_meta_approval' | 'approved' | 'rejected';
  channel: 'whatsapp' | 'voice_fallback';
  scheduled_for: string;
  payload: Record<string, unknown>;
  status:
    | 'scheduled'
    | 'sent'
    | 'awaiting_template_approval'
    | 'awaiting_webhook_config'
    | 'failed'
    | 'cancelled';
  attempts: number;
  last_error: string | null;
  sent_at: string | null;
};

export type ApprovalRequest = {
  id: string;
  action_type:
    | 'send_email'
    | 'reschedule_event'
    | 'create_calendar_event'
    | 'voice_call'
    | 'crm_stage_change'
    | 'send_whatsapp_template';
  title: string;
  summary: string | null;
  payload: Record<string, unknown>;
  status: 'pending' | 'approved' | 'rejected' | 'executed' | 'failed';
  error_message: string | null;
  created_at: string;
};

export type Opportunity = {
  id: string;
  title: string;
  summary: string | null;
  url: string;
  source_provider: 'tavily' | 'linkup' | 'manual';
  category: 'hackathon' | 'grant' | 'scholarship' | 'job' | 'internship' | 'event' | 'general';
  deadline_at: string | null;
  status: 'new' | 'saved' | 'applied' | 'dismissed';
  relevance_score: number | null;
  created_at: string;
};

export type CalendarEvent = {
  id: string;
  external_event_id: string | null;
  commitment_id: string | null;
  title: string;
  description: string | null;
  start_at: string;
  end_at: string;
  timezone: string;
  meeting_link: string | null;
  source: 'google_calendar' | 'jarvis' | 'manual';
  status: 'confirmed' | 'tentative' | 'cancelled';
  has_conflict: boolean;
};

export type EmailDraft = {
  id: string;
  to_email: string;
  subject: string;
  body: string;
  status: 'draft' | 'awaiting_approval' | 'sent' | 'discarded' | 'failed';
  approval_id: string | null;
  created_at: string;
};

export type IntegrationStatusRow = {
  provider: 'google_calendar' | 'gmail' | 'kipps_whatsapp' | 'kipps_voice' | 'web_search';
  connected: boolean;
  account_label: string | null;
  last_checked_at: string | null;
  last_error: string | null;
};

export type ExtendedWorkspaceData = {
  whatsappLink: WhatsappLink | null;
  kippsContact: KippsContact | null;
  followups: ScheduledFollowup[];
  approvals: ApprovalRequest[];
  opportunities: Opportunity[];
  calendarEvents: CalendarEvent[];
  emailDrafts: EmailDraft[];
  integrationStatuses: IntegrationStatusRow[];
  migrationPending: boolean;
};

export async function loadExtendedWorkspaceData(): Promise<ExtendedWorkspaceData> {
  const [waRes, contactRes, fuRes, appRes, oppRes, calRes, emailRes, intRes] = await Promise.all([
    supabase.from('whatsapp_links').select('*').maybeSingle(),
    supabase.from('kipps_contacts').select('*').maybeSingle(),
    supabase
      .from('scheduled_followups')
      .select('*')
      .order('scheduled_for', { ascending: true })
      .limit(40),
    supabase
      .from('approval_requests')
      .select('*')
      .order('created_at', { ascending: false })
      .limit(40),
    supabase
      .from('opportunities')
      .select('*')
      .order('created_at', { ascending: false })
      .limit(40),
    supabase
      .from('calendar_events')
      .select('*')
      .order('start_at', { ascending: true })
      .limit(40),
    supabase
      .from('email_drafts')
      .select('*')
      .order('created_at', { ascending: false })
      .limit(30),
    supabase.from('integration_status').select('*'),
  ]);

  const anyMissingTable = [waRes, contactRes, fuRes, appRes, oppRes, calRes, emailRes, intRes].some(
    (r) => r.error?.code === 'PGRST205' || r.error?.message?.includes('does not exist')
  );

  return {
    whatsappLink: (waRes.data ?? null) as WhatsappLink | null,
    kippsContact: (contactRes.data ?? null) as KippsContact | null,
    followups: (fuRes.data ?? []) as ScheduledFollowup[],
    approvals: (appRes.data ?? []) as ApprovalRequest[],
    opportunities: (oppRes.data ?? []) as Opportunity[],
    calendarEvents: (calRes.data ?? []) as CalendarEvent[],
    emailDrafts: (emailRes.data ?? []) as EmailDraft[],
    integrationStatuses: (intRes.data ?? []) as IntegrationStatusRow[],
    migrationPending: anyMissingTable,
  };
}

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL as string | undefined
)
  ?.trim()
  .replace(/\/+$/, '');

export const API_BASE_URL_CONFIGURED = Boolean(API_BASE_URL);

export const BACKEND_NOT_CONFIGURED_MESSAGE =
  'VITE_API_BASE_URL is not set, so the dashboard cannot reach the JARVIS backend. ' +
  'Add VITE_API_BASE_URL=http://localhost:8000 to .env and restart the dev server.';

export function getApiBaseUrl(): string | null {
  return API_BASE_URL ?? null;
}

async function invokeBackendApi<T>(
  path: string,
  init: RequestInit
): Promise<{ ok: boolean; data?: T; error?: string } | null> {
  if (!API_BASE_URL) return null;
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session?.access_token) return null;

  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${session.access_token}`,
        ...(init.headers ?? {}),
      },
    });
    const body = (await response.json().catch(() => ({}))) as {
      error?: { message?: string };
      detail?: string;
    };
    if (!response.ok) {
      return {
        ok: false,
        error:
          body.error?.message ??
          body.detail ??
          `Request failed (${response.status})`,
      };
    }
    return { ok: true, data: body as T };
  } catch (err) {
    return {
      ok: false,
      error: err instanceof Error ? err.message : 'Backend unavailable',
    };
  }
}

export async function startGoogleOAuthFlow(): Promise<{
  ok: boolean;
  url?: string;
  error?: string;
}> {
  const backendRes = await invokeBackendApi<{
    configured: boolean;
    authorization_url?: string | null;
  }>('/api/v1/oauth/google/start', { method: 'GET' });
  if (backendRes !== null) {
    if (backendRes.ok && backendRes.data?.configured && backendRes.data.authorization_url) {
      return { ok: true, url: backendRes.data.authorization_url };
    }
    return {
      ok: false,
      error:
        backendRes.error ??
        'GOOGLE_CLIENT_ID & GOOGLE_CLIENT_SECRET are not configured yet.',
    };
  }

  const res = await invokeEdgeFunction<{ ok: boolean; url?: string; error?: string }>(
    'google-oauth',
    {}
  );
  return {
    ok: Boolean(res.ok && res.data?.url),
    url: res.data?.url,
    error: res.data?.error ?? res.error,
  };
}

export async function scheduleCalendarEvent(input: {
  title: string;
  start_at: string;
  end_at: string;
  timezone?: string;
  commitment_id?: string | null;
}): Promise<{ ok: boolean; source?: string; has_conflict?: boolean; error?: string }> {
  const backendRes = await invokeBackendApi<CalendarEvent>('/api/v1/calendar/events', {
    method: 'POST',
    body: JSON.stringify({
      title: input.title,
      start_at: input.start_at,
      end_at: input.end_at,
      timezone: input.timezone ?? 'Asia/Kolkata',
      commitment_id: input.commitment_id ?? null,
    }),
  });
  if (backendRes !== null) {
    return {
      ok: backendRes.ok,
      source: backendRes.data?.source,
      has_conflict: backendRes.data?.has_conflict,
      error: backendRes.error,
    };
  }

  const res = await invokeEdgeFunction<{ ok: boolean; source?: string; error?: string }>(
    'calendar-actions',
    {
      action: 'create_event',
      title: input.title,
      start_at: input.start_at,
      end_at: input.end_at,
      timezone: input.timezone ?? 'Asia/Kolkata',
      commitment_id: input.commitment_id ?? null,
    }
  );
  return {
    ok: Boolean(res.ok && res.data?.ok),
    source: res.data?.source,
    error: res.data?.error ?? res.error,
  };
}

export async function createEmailDraft(input: {
  to_email: string;
  subject: string;
  body: string;
}): Promise<{ ok: boolean; error?: string }> {
  const backendRes = await invokeBackendApi<EmailDraft>('/api/v1/email/drafts', {
    method: 'POST',
    body: JSON.stringify(input),
  });
  if (backendRes !== null) {
    return { ok: backendRes.ok, error: backendRes.error };
  }

  const res = await invokeEdgeFunction<{ ok: boolean; error?: string }>('gmail-actions', {
    action: 'draft',
    ...input,
  });
  return { ok: Boolean(res.ok && res.data?.ok), error: res.data?.error ?? res.error };
}

export async function decideEmailApproval(input: {
  approval_id: string;
  decision: 'approve' | 'reject';
  draft_id?: string | null;
}): Promise<{ ok: boolean; status?: string; error?: string }> {
  if (input.draft_id && API_BASE_URL) {
    const decisionRes = await invokeBackendApi<{ status: string }>(
      `/api/v1/email/drafts/${input.draft_id}/approval`,
      {
        method: 'POST',
        body: JSON.stringify({ decision: input.decision }),
      }
    );
    if (decisionRes === null) {
      return { ok: false, error: 'Authentication required' };
    }
    if (!decisionRes.ok) {
      return { ok: false, error: decisionRes.error };
    }
    if (input.decision === 'approve') {
      const sendRes = await invokeBackendApi<{ ok: boolean }>(
        `/api/v1/email/drafts/${input.draft_id}/send`,
        {
          method: 'POST',
          body: JSON.stringify({ idempotency_key: input.approval_id }),
        }
      );
      if (sendRes && !sendRes.ok) {
        return { ok: false, error: sendRes.error };
      }
      return { ok: true, status: 'executed' };
    }
    return { ok: true, status: decisionRes.data?.status ?? 'rejected' };
  }

  const res = await invokeEdgeFunction<{ ok: boolean; status?: string; error?: string }>(
    'approval-execute',
    { approval_id: input.approval_id, decision: input.decision }
  );
  return {
    ok: Boolean(res.ok && res.data?.ok),
    status: res.data?.status,
    error: res.data?.error ?? res.error,
  };
}

export async function discoverWebOpportunities(input: {
  query: string;
  opportunity_type?: string;
  save?: boolean;
}): Promise<{ ok: boolean; count?: number; error?: string }> {
  const backendRes = await invokeBackendApi<{
    ok: boolean;
    opportunities?: unknown[];
    saved_records?: unknown[];
  }>('/api/v1/web/opportunities/discover', {
    method: 'POST',
    body: JSON.stringify({
      query: input.query,
      opportunity_type: input.opportunity_type ?? 'hackathon',
      save: input.save ?? true,
    }),
  });
  if (backendRes !== null) {
    const count =
      backendRes.data?.saved_records?.length ??
      backendRes.data?.opportunities?.length ??
      0;
    return { ok: backendRes.ok, count, error: backendRes.error };
  }

  const res = await invokeEdgeFunction<{
    ok: boolean;
    results?: unknown[];
    error?: string;
  }>('web-search', {
    query: input.query,
    category: input.opportunity_type ?? 'hackathon',
    save: input.save ?? true,
  });
  return {
    ok: Boolean(res.ok && res.data?.ok),
    count: res.data?.results?.length ?? 0,
    error: res.data?.error ?? res.error,
  };
}

export type AgentToolOutcome = {
  step_index: number;
  tool_name: string;
  status: string;
  summary: string;
  data?: Record<string, unknown>;
  approval_id?: string | null;
  error?: string | null;
};

export type AgentChatMessage = {
  role: 'user' | 'assistant';
  content: string;
  timestamp: string;
  outcomes?: AgentToolOutcome[];
};

export type AgentMessageResult = {
  ok: boolean;
  reply?: string;
  session_id?: string;
  execution_id?: string;
  status?: string;
  outcomes?: AgentToolOutcome[];
  error?: string;
};

export async function sendAgentMessage(input: {
  message: string;
  session_id?: string | null;
  timezone?: string;
}): Promise<AgentMessageResult> {
  const backendRes = await invokeBackendApi<{
    session_id: string;
    execution_id: string;
    status: string;
    reply: string;
    outcomes?: AgentToolOutcome[];
  }>('/api/v1/agent/message', {
    method: 'POST',
    body: JSON.stringify({
      message: input.message,
      session_id: input.session_id ?? null,
      timezone:
        input.timezone ??
        (Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Kolkata'),
    }),
  });

  if (backendRes === null) {
    return { ok: false, error: BACKEND_NOT_CONFIGURED_MESSAGE };
  }
  if (!backendRes.ok) {
    return { ok: false, error: backendRes.error ?? 'The backend rejected the message.' };
  }
  return {
    ok: true,
    reply: backendRes.data?.reply,
    session_id: backendRes.data?.session_id,
    execution_id: backendRes.data?.execution_id,
    status: backendRes.data?.status,
    outcomes: backendRes.data?.outcomes ?? [],
  };
}

export type AgentSessionHistory = {
  ok: boolean;
  sessionId?: string | null;
  messages?: AgentChatMessage[];
  error?: string;
};

export type AgentSessionSummary = { session_id: string; title?: string; messages?: AgentChatMessage[]; updated_at?: string };

export async function loadAgentSessions(): Promise<{ ok: boolean; sessions: AgentSessionSummary[]; error?: string }> {
  const result = await invokeBackendApi<AgentSessionSummary[]>('/api/v1/agent/sessions', { method: 'GET' });
  if (result === null) return { ok: false, sessions: [], error: BACKEND_NOT_CONFIGURED_MESSAGE };
  if (!result.ok) return { ok: false, sessions: [], error: result.error ?? 'Could not load conversations.' };
  return { ok: true, sessions: result.data ?? [] };
}

export async function loadAgentSessionById(sessionId: string): Promise<AgentSessionHistory> {
  const result = await invokeBackendApi<{ session_id: string; messages?: AgentChatMessage[] }>(
    `/api/v1/agent/sessions/${encodeURIComponent(sessionId)}`, { method: 'GET' }
  );
  if (result === null) return { ok: false, error: BACKEND_NOT_CONFIGURED_MESSAGE };
  if (!result.ok) return { ok: false, error: result.error ?? 'Could not load the conversation.' };
  return { ok: true, sessionId: result.data?.session_id ?? sessionId, messages: result.data?.messages ?? [] };
}

export async function renameAgentSession(sessionId: string, title: string): Promise<{ ok: boolean; session?: AgentSessionSummary; error?: string }> {
  const result = await invokeBackendApi<AgentSessionSummary>(`/api/v1/agent/sessions/${encodeURIComponent(sessionId)}`, { method: 'PATCH', body: JSON.stringify({ title }) });
  if (result === null) return { ok: false, error: BACKEND_NOT_CONFIGURED_MESSAGE };
  return result.ok ? { ok: true, session: result.data } : { ok: false, error: result.error };
}

export async function deleteAgentSession(sessionId: string): Promise<{ ok: boolean; error?: string }> {
  const result = await invokeBackendApi<void>(`/api/v1/agent/sessions/${encodeURIComponent(sessionId)}`, { method: 'DELETE' });
  if (result === null) return { ok: false, error: BACKEND_NOT_CONFIGURED_MESSAGE };
  return { ok: result.ok, error: result.error };
}

export async function completeAgentTask(taskId: string): Promise<{ ok: boolean; error?: string }> {
  const result = await invokeBackendApi<unknown>(`/api/v1/tasks/${encodeURIComponent(taskId)}/complete`, { method: 'POST' });
  if (result === null) return { ok: false, error: BACKEND_NOT_CONFIGURED_MESSAGE };
  return { ok: result.ok, error: result.error };
}

export async function saveDiscoveredOpportunity(input: { title: string; summary: string; url: string; source_provider: 'tavily' | 'linkup'; category: string; deadline_at?: string | null }): Promise<{ ok: boolean; error?: string }> {
  const result = await invokeBackendApi<unknown>('/api/v1/web/opportunities', { method: 'POST', body: JSON.stringify(input) });
  if (result === null) return { ok: false, error: BACKEND_NOT_CONFIGURED_MESSAGE };
  return { ok: result.ok, error: result.error };
}

/** Read the newest conversation back from the backend so a refresh keeps it. */
export async function loadAgentSession(): Promise<AgentSessionHistory> {
  const listRes = await invokeBackendApi<
    Array<{ session_id: string; messages?: AgentChatMessage[]; updated_at?: string }>
  >('/api/v1/agent/sessions', { method: 'GET' });

  if (listRes === null) {
    return { ok: false, error: BACKEND_NOT_CONFIGURED_MESSAGE };
  }
  if (!listRes.ok) {
    return { ok: false, error: listRes.error ?? 'Could not load conversations.' };
  }

  const sessions = listRes.data ?? [];
  if (sessions.length === 0) {
    return { ok: true, sessionId: null, messages: [] };
  }
  const newest = sessions[0];
  const detail = await invokeBackendApi<{ session_id: string; messages?: AgentChatMessage[] }>(
    `/api/v1/agent/sessions/${newest.session_id}`,
    { method: 'GET' }
  );
  if (detail === null) {
    return { ok: false, error: BACKEND_NOT_CONFIGURED_MESSAGE };
  }
  if (!detail.ok) {
    return { ok: false, error: detail.error ?? 'Could not load the conversation.' };
  }
  return {
    ok: true,
    sessionId: detail.data?.session_id ?? newest.session_id,
    messages: detail.data?.messages ?? newest.messages ?? [],
  };
}

export type AgentDiagnostics = {
  ready: boolean;
  chat_planner: 'gemini' | 'rule_based';
  gemini_model: string;
  web_search_provider: 'tavily' | 'linkup' | 'none';
  google_oauth_configured: boolean;
  kipps_configured: boolean;
  blocking_issues: string[];
  warnings: string[];
};

/** What the backend can actually do right now, so the UI never pretends. */
export async function fetchDiagnostics(): Promise<AgentDiagnostics | null> {
  const res = await invokeBackendApi<AgentDiagnostics>('/api/v1/diagnostics', { method: 'GET' });
  if (res === null || !res.ok || !res.data) return null;
  return res.data;
}

export async function invokeEdgeFunction<T = Record<string, unknown>>(
  name: string,
  body: Record<string, unknown> = {}
): Promise<{ ok: boolean; data?: T; error?: string; unavailable?: boolean }> {
  try {
    const { data, error } = await supabase.functions.invoke(name, { body });
    if (error) {
      const msg = error.message || `Function ${name} failed`;
      const unavailable =
        /failed to send a request|404|not found|functionsfetcherror/i.test(msg);
      return { ok: false, error: msg, unavailable };
    }
    return { ok: true, data: data as T };
  } catch (err) {
    const msg = err instanceof Error ? err.message : `Function ${name} unavailable`;
    return { ok: false, error: msg, unavailable: true };
  }
}

export async function generateWhatsAppLinkCode(): Promise<{
  code: string;
  viaEdge: boolean;
  error?: string;
}> {
  const backendRes = await invokeBackendApi<{
    verification_code?: string | null;
  }>('/api/v1/kipps/whatsapp/link', { method: 'POST' });
  if (backendRes !== null) {
    if (backendRes.ok && backendRes.data?.verification_code) {
      return { code: backendRes.data.verification_code, viaEdge: true };
    }
    return {
      code: '',
      viaEdge: false,
      error: backendRes.error ?? 'Could not generate WhatsApp verification code.',
    };
  }

  const edge = await invokeEdgeFunction<{ ok: boolean; link?: WhatsappLink; error?: string }>(
    'whatsapp-link',
    { action: 'generate_code' }
  );
  if (edge.ok && edge.data?.link?.verification_code) {
    return { code: edge.data.link.verification_code, viaEdge: true };
  }
  return {
    code: '',
    viaEdge: false,
    error: edge.error ?? 'Deploy whatsapp-link Edge Function to generate server-verified codes.',
  };
}

export function detectCalendarConflicts(
  candidateStart: string,
  candidateEnd: string,
  existing: CalendarEvent[]
): CalendarEvent[] {
  const startMs = new Date(candidateStart).getTime();
  const endMs = new Date(candidateEnd).getTime();
  return existing.filter(
    (e) =>
      e.status !== 'cancelled' &&
      startMs < new Date(e.end_at).getTime() &&
      new Date(e.start_at).getTime() < endMs
  );
}

export const KIPPS_TEMPLATES: Array<{
  name: KippsTemplateName;
  label: string;
  purpose: string;
  metaStatus: string;
}> = [
  {
    name: 'jarvis_commitment_reminder',
    label: 'Commitment Reminder',
    purpose: 'Sent before an upcoming deadline with the commitment title and due time.',
    metaStatus: 'Pending Meta approval',
  },
  {
    name: 'jarvis_completion_check',
    label: 'Completion Check',
    purpose: 'Sent after a deadline to ask whether it is done or needs rescheduling.',
    metaStatus: 'Pending Meta approval',
  },
  {
    name: 'jarvis_daily_agenda',
    label: 'Daily Agenda',
    purpose: 'Morning summary of active commitments, deadlines, and scheduled blocks.',
    metaStatus: 'Pending Meta approval',
  },
];
