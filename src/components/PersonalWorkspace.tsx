import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import type { User } from '@supabase/supabase-js';
import {
  ArrowUpRight,
  BarChart3,
  BellRing,
  BookOpen,
  Bot,
  Brain,
  CalendarDays,
  Check,
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  Clock3,
  Lightbulb,
  ListChecks,
  LogOut,
  Mail,
  MessageCircle,
  PhoneCall,
  Plug,
  Plus,
  RefreshCw,
  Repeat2,
  Search,
  Settings2,
  Sparkles,
  Target,
  Trash2,
} from 'lucide-react';
import { isSupabaseConfigured, supabase } from '@/lib/supabase';
import {
  KIPPS_TEMPLATES,
  createEmailDraft,
  decideEmailApproval,
  detectCalendarConflicts,
  discoverWebOpportunities,
  generateWhatsAppLinkCode,
  invokeEdgeFunction,
  loadExtendedWorkspaceData,
  scheduleCalendarEvent,
  sendAgentMessage,
  startGoogleOAuthFlow,
  type ExtendedWorkspaceData,
  type KippsContactStage,
} from '@/lib/jarvisEngine';
import {
  createPersonalCommitment,
  createPersonalGoal,
  createPersonalNote,
  deletePersonalCommitment,
  deletePersonalGoal,
  deletePersonalNote,
  getKippsWhatsAppUrl,
  getUserGreetingName,
  getUserInitials,
  loadPersonalWorkspaceData,
  logPersonalActivity,
  promoteNoteToCommitment,
  seedStarterPersonalData,
  updatePersonalCommitment,
  updatePersonalGoal,
  type ActivityCategory,
  type Commitment,
  type CommitmentPriority,
  type CommitmentSource,
  type CommitmentStatus,
  type Goal,
  type GoalTimeframe,
  type NoteType,
  type PersonalNote,
  type PersonalWorkspaceState,
} from '@/lib/personalData';

type ModuleId =
  | 'command-center'
  | 'commitments'
  | 'calendar'
  | 'goals'
  | 'opportunity'
  | 'second-brain'
  | 'conversations'
  | 'followups'
  | 'approvals'
  | 'analytics'
  | 'timeline'
  | 'integrations'
  | 'settings';

const navItems: Array<{ id: ModuleId; label: string; icon: typeof Sparkles }> = [
  { id: 'command-center', label: 'Personal Command Center', icon: Sparkles },
  { id: 'commitments', label: 'Commitments', icon: ListChecks },
  { id: 'calendar', label: 'Smart Calendar', icon: CalendarDays },
  { id: 'goals', label: 'Goals and Habits', icon: Target },
  { id: 'opportunity', label: 'Opportunity Intelligence', icon: Lightbulb },
  { id: 'second-brain', label: 'Second Brain', icon: Brain },
  { id: 'conversations', label: 'Conversations', icon: MessageCircle },
  { id: 'followups', label: 'Autonomous Follow-ups', icon: Repeat2 },
  { id: 'approvals', label: 'Attention and Approvals', icon: BellRing },
  { id: 'analytics', label: 'Growth Analytics', icon: BarChart3 },
  { id: 'timeline', label: 'Activity Timeline', icon: Clock3 },
  { id: 'integrations', label: 'Integrations', icon: Plug },
  { id: 'settings', label: 'Settings', icon: Settings2 },
];

const formatDueDate = (value: string | null): string => {
  if (!value) return 'No deadline';
  return new Intl.DateTimeFormat('en-IN', {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
  }).format(new Date(value));
};

const formatActivityDate = (value: string): string =>
  new Intl.DateTimeFormat('en-IN', { month: 'short', day: 'numeric' }).format(new Date(value));

const startOfToday = (): Date => {
  const d = new Date();
  d.setHours(0, 0, 0, 0);
  return d;
};

const formatAgendaDue = (value: string | null): string => {
  if (!value) return 'No deadline';
  const due = new Date(value);
  const today = startOfToday();
  const tomorrow = new Date(today.getTime() + 86_400_000);
  const clock = new Intl.DateTimeFormat('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false });
  if (due < today) {
    return new Intl.DateTimeFormat('en-IN', { weekday: 'short', day: 'numeric', month: 'short' }).format(due);
  }
  if (due < tomorrow) return clock.format(due);
  if (due < new Date(today.getTime() + 2 * 86_400_000)) return 'Tomorrow';
  return new Intl.DateTimeFormat('en-IN', { weekday: 'short', day: 'numeric', month: 'short' }).format(due);
};

const formatRelativeTime = (value: string): string => {
  const diff = Date.now() - new Date(value).getTime();
  const minutes = Math.round(diff / 60_000);
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  if (days < 7) return `${days}d ago`;
  return formatActivityDate(value);
};

const SOURCE_LABELS: Record<CommitmentSource, string> = {
  manual: 'Manual',
  whatsapp: 'WhatsApp',
  voice: 'Voice',
  screenshot: 'Screenshot',
  calendar: 'Calendar',
  jarvis: 'Jarvis',
};

const ACTIVITY_LABELS: Record<ActivityCategory, string> = {
  commitment: 'Commitment',
  calendar: 'Calendar',
  goal: 'Goal',
  habit: 'Habit',
  conversation: 'Conversation',
  automation: 'Automation',
  integration: 'Integration',
};

const GOAL_TIMEFRAME_LABELS: Record<GoalTimeframe, string> = {
  this_week: 'This week',
  this_month: 'This month',
  this_quarter: 'This quarter',
  this_year: 'This year',
};

type AgendaBucket = {
  key: 'overdue' | 'today' | 'week';
  label: string;
  empty: string;
  items: Commitment[];
};

const getGreetingPrefix = (): string => {
  const hour = new Date().getHours();
  if (hour < 12) return 'Good morning';
  if (hour < 17) return 'Good afternoon';
  return 'Good evening';
};

const emptyExtended: ExtendedWorkspaceData = {
  whatsappLink: null,
  kippsContact: null,
  followups: [],
  approvals: [],
  opportunities: [],
  calendarEvents: [],
  emailDrafts: [],
  integrationStatuses: [],
  migrationPending: false,
};

export function PersonalWorkspace({
  user,
  onSignOut,
}: {
  user: User;
  onSignOut: () => Promise<void> | void;
}) {
  const [activeModule, setActiveModule] = useState<ModuleId>('command-center');
  const [state, setState] = useState<PersonalWorkspaceState>({
    commitments: [],
    goals: [],
    activities: [],
    notes: [],
  });
  const [extended, setExtended] = useState<ExtendedWorkspaceData>(emptyExtended);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);
  const [statusNotice, setStatusNotice] = useState<string | null>(null);

  const [commitmentFilter, setCommitmentFilter] = useState<'all' | 'active' | CommitmentStatus>('all');
  const [timelineFilter, setTimelineFilter] = useState<'all' | ActivityCategory>('all');

  const [newTitle, setNewTitle] = useState('');
  const [newDetails, setNewDetails] = useState('');
  const [newPriority, setNewPriority] = useState<CommitmentPriority>('normal');
  const [newSource, setNewSource] = useState<CommitmentSource>('manual');
  const [newDueDate, setNewDueDate] = useState('');
  const [nlPrompt, setNlPrompt] = useState('');

  const [goalTitle, setGoalTitle] = useState('');
  const [goalDetails, setGoalDetails] = useState('');
  const [goalTimeframe, setGoalTimeframe] = useState<GoalTimeframe>('this_month');

  const [noteTitle, setNoteTitle] = useState('');
  const [noteContent, setNoteContent] = useState('');
  const [noteType, setNoteType] = useState<NoteType>('idea');

  const [searchQuery, setSearchQuery] = useState('');
  const [crmPhone, setCrmPhone] = useState('');
  const [crmStage, setCrmStage] = useState<KippsContactStage>('active');
  const [crmTags, setCrmTags] = useState('jarvis_user, hackathon');
  const [emailTo, setEmailTo] = useState('');
  const [emailSubject, setEmailSubject] = useState('');
  const [emailBody, setEmailBody] = useState('');
  const [eventTitle, setEventTitle] = useState('');
  const [eventStart, setEventStart] = useState('');

  const kippsWhatsAppUrl = getKippsWhatsAppUrl();

  const refreshData = useCallback(async () => {
    setLoading(true);
    setWorkspaceError(null);
    try {
      const [next, ext] = await Promise.all([
        loadPersonalWorkspaceData(),
        loadExtendedWorkspaceData(),
      ]);
      setState(next);
      setExtended(ext);
      if (ext.kippsContact?.phone_e164) {
        setCrmPhone((prev) => prev || ext.kippsContact!.phone_e164);
        setCrmStage(ext.kippsContact.stage);
      }
    } catch (err) {
      setWorkspaceError(
        err instanceof Error ? err.message : 'Your workspace data could not be loaded yet.'
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshData();
  }, [refreshData]);

  // Real-time Supabase synchronization across dashboard tables
  useEffect(() => {
    if (!isSupabaseConfigured || typeof supabase.channel !== 'function') return;
    const channel = supabase
      .channel(`jarvis-realtime-${user.id}`)
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'personal_commitments' },
        () => void refreshData()
      )
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'personal_goals' },
        () => void refreshData()
      )
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'personal_activity' },
        () => void refreshData()
      )
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'personal_notes' },
        () => void refreshData()
      )
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'approval_requests' },
        () => void refreshData()
      )
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'scheduled_followups' },
        () => void refreshData()
      )
      .subscribe();

    return () => {
      void supabase.removeChannel(channel);
    };
  }, [user.id, refreshData]);

  const runMutation = async (action: () => Promise<void>, notice?: string) => {
    setSaving(true);
    setWorkspaceError(null);
    setStatusNotice(null);
    try {
      await action();
      if (notice) setStatusNotice(notice);
      await refreshData();
    } catch (err) {
      setWorkspaceError(err instanceof Error ? err.message : 'Unable to save workspace update.');
    } finally {
      setSaving(false);
    }
  };

  const handleAddCommitment = async (event: FormEvent) => {
    event.preventDefault();
    const title = newTitle.trim();
    if (!title) return;
    await runMutation(async () => {
      await createPersonalCommitment({
        title,
        details: newDetails.trim() || null,
        priority: newPriority,
        source: newSource,
        due_at: newDueDate ? new Date(`${newDueDate}T18:00:00`).toISOString() : null,
      });
      setNewTitle('');
      setNewDetails('');
      setNewDueDate('');
    }, 'Commitment saved.');
  };

  const handleNlExtract = async (event: FormEvent) => {
    event.preventDefault();
    const text = nlPrompt.trim();
    if (!text) return;
    setSaving(true);
    setWorkspaceError(null);
    setStatusNotice(null);
    try {
      const agentRes = await sendAgentMessage({ message: text });
      if (agentRes !== null) {
        if (agentRes.ok) {
          setStatusNotice(agentRes.reply ?? 'Processed by JARVIS Orchestrator.');
          setNlPrompt('');
          await refreshData();
        } else {
          setWorkspaceError(agentRes.error ?? 'Agent orchestration failed.');
        }
        return;
      }

      const res = await invokeEdgeFunction<{
        ok: boolean;
        engine?: string;
        summary?: string;
        error?: string;
      }>('nl-extract', { text, save: true, source: 'manual' });

      if (res.ok && res.data?.ok) {
        setStatusNotice(`${res.data.summary ?? 'Extracted items.'} (${res.data.engine ?? 'edge'})`);
        setNlPrompt('');
        await refreshData();
        return;
      }

      // Honest fallback when nl-extract Edge Function is not deployed yet
      await createPersonalCommitment({
        title: text.slice(0, 110),
        details: text,
        priority: /\burgent|deadline|interview|tonight|important\b/i.test(text) ? 'high' : 'normal',
        source: 'jarvis',
      });
      setStatusNotice(
        `Saved commitment locally (deploy nl-extract Edge Function for full multi-item AI extraction).`
      );
      setNlPrompt('');
      await refreshData();
    } catch (err) {
      setWorkspaceError(err instanceof Error ? err.message : 'Extraction failed.');
    } finally {
      setSaving(false);
    }
  };

  const handleToggleCommitment = async (commitment: Commitment) => {
    const nextStatus: CommitmentStatus =
      commitment.status === 'completed' ? 'planned' : 'completed';
    await runMutation(() =>
      updatePersonalCommitment(
        commitment.id,
        {
          status: nextStatus,
          completed_at: nextStatus === 'completed' ? new Date().toISOString() : null,
        },
        nextStatus === 'completed'
          ? `Completed: ${commitment.title}`
          : `Reopened: ${commitment.title}`
      )
    );
  };

  const handleAddGoal = async (event: FormEvent) => {
    event.preventDefault();
    const title = goalTitle.trim();
    if (!title) return;
    await runMutation(async () => {
      await createPersonalGoal({
        title,
        details: goalDetails.trim() || null,
        timeframe: goalTimeframe,
      });
      setGoalTitle('');
      setGoalDetails('');
    }, 'Goal created.');
  };

  const handleAdjustGoal = async (goal: Goal, delta: number) => {
    const nextProgress = Math.max(0, Math.min(100, goal.progress + delta));
    const nextStatus = nextProgress === 100 ? 'completed' : 'active';
    await runMutation(() =>
      updatePersonalGoal(
        goal.id,
        { progress: nextProgress, status: nextStatus },
        `Updated goal "${goal.title}" to ${nextProgress}%`
      )
    );
  };

  const handleAddNote = async (event: FormEvent) => {
    event.preventDefault();
    const title = noteTitle.trim();
    const content = noteContent.trim();
    if (!title || !content) return;
    await runMutation(async () => {
      await createPersonalNote({ title, content, note_type: noteType });
      setNoteTitle('');
      setNoteContent('');
    }, 'Saved to Second Brain.');
  };

  const handleGenerateWaCode = async () => {
    setSaving(true);
    setWorkspaceError(null);
    setStatusNotice(null);
    const res = await generateWhatsAppLinkCode();
    if (res.viaEdge && res.code) {
      setStatusNotice(`Send "LINK ${res.code}" from your WhatsApp to verify your account.`);
      await refreshData();
    } else {
      setWorkspaceError(res.error ?? 'Could not generate linking code.');
    }
    setSaving(false);
  };

  const handleKippsSync = async (channel: 'whatsapp' | 'voice_fallback' = 'whatsapp') => {
    setSaving(true);
    setWorkspaceError(null);
    setStatusNotice(null);
    const res = await invokeEdgeFunction<{
      ok: boolean;
      sync_status?: string;
      error?: string | null;
    }>('kipps-sync', {
      action: 'sync_contact',
      phone: crmPhone.trim(),
      stage: crmStage,
      tags: crmTags.split(',').map((t) => t.trim()).filter(Boolean),
      channel,
    });
    if (res.ok) {
      setStatusNotice(
        res.data?.ok
          ? `Kipps CRM synced (${crmStage}) via ${channel}.`
          : `Sync status: ${res.data?.sync_status ?? 'unconfigured'} — ${res.data?.error ?? 'Set KIPPS_API_KEY & KIPPS_WORKFLOW_WEBHOOK_URL.'}`
      );
      await refreshData();
    } else {
      setWorkspaceError(res.error ?? 'kipps-sync Edge Function not deployed yet.');
    }
    setSaving(false);
  };

  const handleTestKipps = async () => {
    setSaving(true);
    setWorkspaceError(null);
    setStatusNotice(null);
    const res = await invokeEdgeFunction<{ ok: boolean; message: string }>('kipps-sync', {
      action: 'test_credentials',
    });
    if (res.ok && res.data) {
      if (res.data.ok) setStatusNotice(`Kipps API valid: ${res.data.message}`);
      else setWorkspaceError(`Kipps API check: ${res.data.message}`);
    } else {
      setWorkspaceError(res.error ?? 'Deploy kipps-sync Edge Function first.');
    }
    setSaving(false);
  };

  const handleStartGoogleOAuth = async () => {
    setSaving(true);
    setWorkspaceError(null);
    setStatusNotice(null);
    const res = await startGoogleOAuthFlow();
    if (res.ok && res.url) {
      window.location.href = res.url;
      return;
    }
    setWorkspaceError(
      res.error ?? 'GOOGLE_CLIENT_ID & GOOGLE_CLIENT_SECRET are not configured yet.'
    );
    setSaving(false);
  };

  const handleWebSearch = async (event: FormEvent) => {
    event.preventDefault();
    if (!searchQuery.trim()) return;
    setSaving(true);
    setWorkspaceError(null);
    setStatusNotice(null);
    const res = await discoverWebOpportunities({
      query: searchQuery.trim(),
      opportunity_type: 'hackathon',
      save: true,
    });
    if (res.ok) {
      setStatusNotice(`Saved ${res.count ?? 0} live search opportunities.`);
      setSearchQuery('');
      await refreshData();
    } else {
      setWorkspaceError(
        res.error ?? 'Configure TAVILY_API_KEY or LINKUP_API_KEY first.'
      );
    }
    setSaving(false);
  };

  const handleDraftEmail = async (event: FormEvent) => {
    event.preventDefault();
    if (!emailTo.trim() || !emailSubject.trim() || !emailBody.trim()) return;
    setSaving(true);
    setWorkspaceError(null);
    setStatusNotice(null);
    const res = await createEmailDraft({
      to_email: emailTo.trim(),
      subject: emailSubject.trim(),
      body: emailBody.trim(),
    });
    if (res.ok) {
      setStatusNotice('Email draft created and queued for your explicit approval.');
      setEmailTo('');
      setEmailSubject('');
      setEmailBody('');
      await refreshData();
    } else {
      setWorkspaceError(res.error ?? 'Could not create email draft.');
    }
    setSaving(false);
  };

  const handleScheduleEvent = async (event: FormEvent) => {
    event.preventDefault();
    if (!eventTitle.trim() || !eventStart) return;
    const startIso = new Date(eventStart).toISOString();
    const endIso = new Date(new Date(eventStart).getTime() + 30 * 60_000).toISOString();
    const conflicts = detectCalendarConflicts(startIso, endIso, extended.calendarEvents);
    setSaving(true);
    setWorkspaceError(null);
    setStatusNotice(null);
    const res = await scheduleCalendarEvent({
      title: eventTitle.trim(),
      start_at: startIso,
      end_at: endIso,
    });
    if (res.ok) {
      setStatusNotice(
        conflicts.length || res.has_conflict
          ? `Event scheduled (${res.source ?? 'jarvis'}) — conflict detected with ${Math.max(conflicts.length, 1)} existing event(s).`
          : `Event scheduled (${res.source ?? 'jarvis'}).`
      );
      setEventTitle('');
      setEventStart('');
      await refreshData();
    } else {
      setWorkspaceError(res.error ?? 'Could not schedule calendar event.');
    }
    setSaving(false);
  };

  const handleApprovalDecision = async (approvalId: string, decision: 'approve' | 'reject') => {
    setSaving(true);
    setWorkspaceError(null);
    setStatusNotice(null);
    const matchingDraft = extended.emailDrafts.find((d) => d.approval_id === approvalId);
    const res = await decideEmailApproval({
      approval_id: approvalId,
      decision,
      draft_id: matchingDraft?.id ?? null,
    });
    if (res.ok) {
      setStatusNotice(`Approval updated: ${res.status ?? decision}.`);
      await refreshData();
    } else {
      setWorkspaceError(res.error ?? 'Could not process approval.');
    }
    setSaving(false);
  };

  const { commitments, goals, activities, notes } = state;

  const activeCommitmentsList = useMemo(
    () => commitments.filter((c) => c.status !== 'completed'),
    [commitments]
  );
  const completedCommitments = useMemo(
    () => commitments.filter((c) => c.status === 'completed'),
    [commitments]
  );
  const completionProgress = commitments.length
    ? Math.round((completedCommitments.length / commitments.length) * 100)
    : 0;
  const averageGoalProgress = goals.length
    ? Math.round(goals.reduce((total, goal) => total + goal.progress, 0) / goals.length)
    : 0;

  const scheduledCommitments = useMemo(
    () => activeCommitmentsList.filter((c) => Boolean(c.due_at)),
    [activeCommitmentsList]
  );
  const unscheduledCommitments = useMemo(
    () => activeCommitmentsList.filter((c) => !c.due_at),
    [activeCommitmentsList]
  );
  const followUpCandidates = useMemo(
    () =>
      activeCommitmentsList.filter(
        (c) =>
          c.status === 'snoozed' ||
          c.status === 'in_progress' ||
          (c.due_at && new Date(c.due_at).getTime() <= Date.now() + 48 * 3_600_000)
      ),
    [activeCommitmentsList]
  );
  const approvalCandidates = useMemo(
    () =>
      activeCommitmentsList.filter(
        (c) => c.priority === 'high' || c.status === 'snoozed' || !c.due_at
      ),
    [activeCommitmentsList]
  );
  const stalledGoals = useMemo(
    () => goals.filter((g) => g.status === 'active' && g.progress < 50),
    [goals]
  );

  const agendaBuckets = useMemo<AgendaBucket[]>(() => {
    const today = startOfToday();
    const tomorrow = new Date(today.getTime() + 86_400_000);
    const weekEnd = new Date(today.getTime() + 7 * 86_400_000);
    const dated = activeCommitmentsList
      .filter((c) => Boolean(c.due_at) && c.status !== 'snoozed')
      .sort((a, b) => new Date(a.due_at as string).getTime() - new Date(b.due_at as string).getTime());
    const within = (c: Commitment, from: Date, to: Date) => {
      const t = new Date(c.due_at as string);
      return t >= from && t < to;
    };
    return [
      {
        key: 'overdue',
        label: 'Overdue',
        empty: 'Nothing overdue.',
        items: dated.filter((c) => new Date(c.due_at as string) < today),
      },
      {
        key: 'today',
        label: 'Today',
        empty: 'Nothing due today.',
        items: dated.filter((c) => within(c, today, tomorrow)),
      },
      {
        key: 'week',
        label: 'Next seven days',
        empty: 'The rest of the week is clear.',
        items: dated.filter((c) => within(c, tomorrow, weekEnd)),
      },
    ];
  }, [activeCommitmentsList]);
  const agendaTotal = agendaBuckets.reduce((total, bucket) => total + bucket.items.length, 0);
  const activeGoals = useMemo(() => goals.filter((g) => g.status === 'active'), [goals]);

  const filteredCommitments = useMemo(() => {
    if (commitmentFilter === 'all') return commitments;
    if (commitmentFilter === 'active') return activeCommitmentsList;
    return commitments.filter((c) => c.status === commitmentFilter);
  }, [commitments, activeCommitmentsList, commitmentFilter]);

  const filteredActivities = useMemo(() => {
    if (timelineFilter === 'all') return activities;
    return activities.filter((a) => a.category === timelineFilter);
  }, [activities, timelineFilter]);

  const sourceBreakdown = useMemo(() => {
    const counts = new Map<string, number>();
    for (const item of commitments) {
      counts.set(item.source, (counts.get(item.source) ?? 0) + 1);
    }
    return Array.from(counts.entries());
  }, [commitments]);

  const pendingApprovalsCount = extended.approvals.filter((a) => a.status === 'pending').length;

  const todayLabel = new Intl.DateTimeFormat('en-IN', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  })
    .format(new Date())
    .toUpperCase();

  const activeNav = navItems.find((item) => item.id === activeModule) ?? navItems[0];

  const getStatusForProvider = (provider: string) =>
    extended.integrationStatuses.find((s) => s.provider === provider);

  return (
    <main className="workspace-shell">
      <header className="workspace-topbar">
        <div className="brand brand-dark">
          <span className="brand-symbol">
            <Bot size={18} />
          </span>
          <span>
            jarvis<span className="brand-dot">.</span>
          </span>
        </div>
        <div className="workspace-actions">
          <span className="live-dot" />
          <span className="live-label">Realtime synced</span>
          {user.email && <span className="user-email-pill">{user.email}</span>}
          <button type="button" className="signout-button" onClick={onSignOut}>
            <LogOut size={14} />
            <span>Sign out</span>
          </button>
          <div className="avatar" title={user.email ?? 'Signed in user'}>
            {getUserInitials(user)}
          </div>
        </div>
      </header>

      <div className="workspace-layout">
        <aside className="workspace-sidebar">
          <p className="workspace-sidebar-label">YOUR JARVIS</p>
          <nav className="workspace-nav" aria-label="Workspace modules">
            {navItems.map((item) => {
              const Icon = item.icon;
              return (
                <button
                  type="button"
                  className={'workspace-nav-item' + (activeModule === item.id ? ' active' : '')}
                  key={item.id}
                  onClick={() => setActiveModule(item.id)}
                >
                  <Icon size={15} />
                  <span>
                    {item.label}
                    {item.id === 'approvals' && pendingApprovalsCount > 0
                      ? ` (${pendingApprovalsCount})`
                      : ''}
                  </span>
                </button>
              );
            })}
          </nav>
        </aside>

        <div className="workspace-content workspace-main" id="command-center">
          <div className="workspace-heading">
            <div>
              <p className="eyebrow light-eyebrow">
                {todayLabel} · {activeNav.label.toUpperCase()}
              </p>
              <h1>
                {activeModule === 'command-center'
                  ? `${getGreetingPrefix()}, ${getUserGreetingName(user)}.`
                  : activeNav.label}
              </h1>
              <p>
                {activeModule === 'command-center'
                  ? 'Your day, with a little more room to think.'
                  : 'Live personal intelligence data synced in real time from Supabase.'}
              </p>
            </div>
            <div className="workspace-heading-buttons">
              <button
                type="button"
                className="outline-light-button"
                onClick={() => void refreshData()}
                disabled={loading}
              >
                <RefreshCw size={15} />
                {loading ? 'Syncing...' : 'Refresh'}
              </button>
              {kippsWhatsAppUrl ? (
                <a
                  className="outline-light-button"
                  href={kippsWhatsAppUrl}
                  target="_blank"
                  rel="noreferrer"
                >
                  <MessageCircle size={17} /> Talk to Jarvis <ArrowUpRight size={16} />
                </a>
              ) : (
                <button
                  type="button"
                  className="outline-light-button"
                  onClick={() => setActiveModule('conversations')}
                >
                  <MessageCircle size={17} /> Talk to Jarvis <ArrowUpRight size={16} />
                </button>
              )}
            </div>
          </div>

          {extended.migrationPending && (
            <div className="workspace-error" role="status">
              <CircleAlert size={16} /> Apply migration{' '}
              <code>20261219123000_jarvis_hackathon_architecture.sql</code> in Supabase to enable
              WhatsApp linking, CRM sync, approvals, opportunities, calendar cache, and email drafts.
            </div>
          )}

          {workspaceError && (
            <div className="workspace-error" role="alert">
              <CircleAlert size={16} /> {workspaceError}
            </div>
          )}

          {statusNotice && (
            <div className="workspace-notice" role="status">
              <CheckCircle2 size={16} /> {statusNotice}
            </div>
          )}

          {activeModule === 'command-center' && (
            <>
              <section className="agenda-card" aria-label="Agenda">
                <div className="card-heading">
                  <div>
                    <p className="eyebrow light-eyebrow">AGENDA</p>
                    <h2>What needs you next</h2>
                  </div>
                  <span className="agenda-summary">
                    {agendaTotal} dated and open
                    {unscheduledCommitments.length
                      ? ` · ${unscheduledCommitments.length} with no deadline`
                      : ''}
                  </span>
                </div>
                <div className="agenda-groups">
                  {agendaBuckets.map((bucket) => (
                    <div className="agenda-group" key={bucket.key}>
                      <div className="agenda-group-head">
                        <span className="agenda-group-title">{bucket.label}</span>
                        <span
                          className={
                            'agenda-count' +
                            (bucket.key === 'overdue' && bucket.items.length ? ' is-alert' : '')
                          }
                        >
                          {bucket.items.length}
                        </span>
                      </div>
                      {bucket.items.length ? (
                        bucket.items.slice(0, 4).map((commitment) => (
                          <div className="agenda-item" key={commitment.id}>
                            <button
                              type="button"
                              className={'commitment-check ' + commitment.priority}
                              title="Mark completed"
                              disabled={saving}
                              onClick={() => void handleToggleCommitment(commitment)}
                            >
                              <Check size={13} />
                            </button>
                            <div className="agenda-item-copy">
                              <strong>{commitment.title}</strong>
                              <span>
                                <span className={'source-chip source-' + commitment.source}>
                                  {SOURCE_LABELS[commitment.source]}
                                </span>
                                {commitment.details ? ` ${commitment.details}` : ''}
                              </span>
                            </div>
                            <span
                              className={
                                'agenda-due' + (bucket.key === 'overdue' ? ' is-overdue' : '')
                              }
                            >
                              {formatAgendaDue(commitment.due_at)}
                            </span>
                          </div>
                        ))
                      ) : (
                        <p className="agenda-empty">{bucket.empty}</p>
                      )}
                    </div>
                  ))}
                </div>
              </section>

              <div className="metric-grid">
                <article className="metric-card">
                  <div className="metric-icon metric-blue">
                    <ListChecks size={18} />
                  </div>
                  <span>Active commitments</span>
                  <strong>{activeCommitmentsList.length}</strong>
                  <small>
                    {commitments.length
                      ? `${scheduledCommitments.length} scheduled with a deadline`
                      : 'Add your first commitment'}
                  </small>
                </article>
                <article className="metric-card">
                  <div className="metric-icon metric-green">
                    <CheckCircle2 size={18} />
                  </div>
                  <span>Weekly completion</span>
                  <strong>{completionProgress}%</strong>
                  <small>
                    {completedCommitments.length} completed from {commitments.length} total
                  </small>
                </article>
                <article className="metric-card">
                  <div className="metric-icon metric-orange">
                    <Target size={18} />
                  </div>
                  <span>Goal momentum</span>
                  <strong>{averageGoalProgress}%</strong>
                  <small>
                    {goals.length ? `${goals.length} tracked goals` : 'Set a goal to build momentum'}
                  </small>
                </article>
              </div>

              <section className="inbox-card" style={{ marginTop: 14 }}>
                <div className="card-heading">
                  <div>
                    <p className="eyebrow light-eyebrow">NATURAL-LANGUAGE CAPTURE</p>
                    <h2>Tell Jarvis what is on your mind</h2>
                  </div>
                </div>
                <form className="quick-capture-form" onSubmit={(e) => void handleNlExtract(e)}>
                  <input
                    type="text"
                    value={nlPrompt}
                    onChange={(e) => setNlPrompt(e.target.value)}
                    placeholder="e.g., Interview Monday, submit proposal Sunday, email rahul@acme.com tomorrow"
                    disabled={saving}
                  />
                  <button
                    type="submit"
                    className="secondary-dark-button compact-btn"
                    disabled={saving}
                  >
                    <Sparkles size={14} /> Extract
                  </button>
                </form>
              </section>

              <div className="workspace-grid">
                <section className="inbox-card" id="commitments">
                  <div className="card-heading">
                    <div>
                      <p className="eyebrow light-eyebrow">WORKING SURFACE</p>
                      <h2>Active commitments</h2>
                    </div>
                    <button
                      type="button"
                      className="text-button"
                      onClick={() => setActiveModule('commitments')}
                    >
                      View all <ChevronRight size={15} />
                    </button>
                  </div>

                  <form className="quick-capture-form" onSubmit={(e) => void handleAddCommitment(e)}>
                    <input
                      type="text"
                      value={newTitle}
                      onChange={(e) => setNewTitle(e.target.value)}
                      placeholder="Add a commitment, promise, or deadline..."
                      disabled={saving}
                    />
                    <button type="submit" className="secondary-dark-button compact-btn" disabled={saving}>
                      <Plus size={14} /> Add
                    </button>
                  </form>

                  <div className="commitment-list">
                    {activeCommitmentsList.length ? (
                      activeCommitmentsList.slice(0, 5).map((commitment) => (
                        <div className="commitment-row" key={commitment.id}>
                          <button
                            type="button"
                            className={'commitment-check ' + commitment.priority}
                            title="Mark completed"
                            disabled={saving}
                            onClick={() => void handleToggleCommitment(commitment)}
                          >
                            <Check size={14} />
                          </button>
                          <div className="commitment-copy">
                            <strong>{commitment.title}</strong>
                            <span>
                              <span className={'source-chip source-' + commitment.source}>
                                {SOURCE_LABELS[commitment.source]}
                              </span>
                              {commitment.details
                                ? ` ${commitment.details}`
                                : ` ${commitment.status.replace('_', ' ')}`}
                            </span>
                          </div>
                          <div className="commitment-due">{formatAgendaDue(commitment.due_at)}</div>
                        </div>
                      ))
                    ) : (
                      <div className="empty-state">
                        <Sparkles size={18} />
                        <strong>Your command center is clear.</strong>
                        <span>
                          Add a commitment above or load a starter plan to test your workspace.
                        </span>
                        <button
                          type="button"
                          className="secondary-dark-button compact-btn"
                          disabled={saving}
                          onClick={() => void runMutation(() => seedStarterPersonalData())}
                        >
                          Load starter plan
                        </button>
                      </div>
                    )}
                  </div>
                </section>

                <section className="case-card weekly-card" id="goals">
                  <div className="case-top">
                    <div className="case-icon">
                      <CalendarDays size={20} />
                    </div>
                    <div>
                      <p className="eyebrow light-eyebrow">WEEKLY RHYTHM</p>
                      <h2>Make room for what matters</h2>
                    </div>
                  </div>
                  <div className="weekly-progress">
                    <div>
                      <span>Completion progress</span>
                      <strong>{completionProgress}%</strong>
                    </div>
                    <div className="progress-track">
                      <span style={{ width: `${completionProgress}%` }} />
                    </div>
                  </div>
                  {activeGoals.length ? (
                    <div className="goal-mini-list">
                      <p className="eyebrow light-eyebrow">GOALS IN FLIGHT</p>
                      {activeGoals.slice(0, 3).map((goal) => (
                        <div className="goal-mini" key={goal.id}>
                          <div className="goal-mini-head">
                            <strong>{goal.title}</strong>
                            <span>{goal.progress}%</span>
                          </div>
                          <div className="progress-track">
                            <span style={{ width: `${goal.progress}%` }} />
                          </div>
                          <span className="goal-mini-meta">
                            {GOAL_TIMEFRAME_LABELS[goal.timeframe]}
                          </span>
                        </div>
                      ))}
                    </div>
                  ) : null}
                  <p>
                    {goals.length
                      ? `${goals.filter((g) => g.status === 'active').length} active goals · ${notes.length} Second Brain memories · ${pendingApprovalsCount} pending approvals.`
                      : 'Your next goal will give Jarvis a better sense of what to protect.'}
                  </p>
                  <button
                    type="button"
                    className="secondary-dark-button"
                    onClick={() => setActiveModule('calendar')}
                  >
                    Plan my week <ArrowUpRight size={16} />
                  </button>
                </section>
              </div>

              <div className="workspace-lower-grid" id="activity">
                <section className="inbox-card">
                  <div className="card-heading">
                    <div>
                      <p className="eyebrow light-eyebrow">RECENTLY</p>
                      <h2>Activity timeline</h2>
                    </div>
                    <button
                      type="button"
                      className="text-button"
                      onClick={() => setActiveModule('timeline')}
                    >
                      Full log <ChevronRight size={15} />
                    </button>
                  </div>
                  <div className="activity-list">
                    {activities.length ? (
                      activities.slice(0, 5).map((activity) => (
                        <div className="activity-row" key={activity.id}>
                          <div className="activity-dot" />
                          <div>
                            <strong>{activity.title}</strong>
                            <span>
                              <span className={'source-chip source-' + activity.category}>
                                {ACTIVITY_LABELS[activity.category]}
                              </span>
                              {activity.details ? ` ${activity.details} · ` : ' '}
                              {formatRelativeTime(activity.created_at)}
                            </span>
                          </div>
                        </div>
                      ))
                    ) : (
                      <div className="empty-state compact">
                        <Clock3 size={18} />
                        <span>Your planning history will appear here.</span>
                      </div>
                    )}
                  </div>
                </section>

                <section className="inbox-card">
                  <div className="card-heading">
                    <div>
                      <p className="eyebrow light-eyebrow">SECOND BRAIN</p>
                      <h2>Keep the thread</h2>
                    </div>
                    <BookOpen size={17} className="muted-icon" />
                  </div>
                  <div className="brain-prompt">
                    <Brain size={18} />
                    <p>
                      {notes.length
                        ? `${notes.length} saved notes in memory. Latest: "${notes[0].title}".`
                        : 'Drop in an idea, promise or screenshot. Jarvis will give it a place and a next step.'}
                    </p>
                  </div>
                  <button
                    type="button"
                    className="secondary-dark-button"
                    onClick={() => setActiveModule('second-brain')}
                  >
                    Open memory <ArrowUpRight size={16} />
                  </button>
                </section>
              </div>
            </>
          )}

          {activeModule === 'commitments' && (
            <div className="module-stack">
              <section className="inbox-card">
                <div className="card-heading">
                  <div>
                    <p className="eyebrow light-eyebrow">NEW COMMITMENT</p>
                    <h2>Capture a promise or deadline</h2>
                  </div>
                </div>
                <form className="module-form" onSubmit={(e) => void handleAddCommitment(e)}>
                  <div className="form-row">
                    <input
                      type="text"
                      value={newTitle}
                      onChange={(e) => setNewTitle(e.target.value)}
                      placeholder="What needs to get done?"
                      required
                    />
                    <input
                      type="date"
                      value={newDueDate}
                      onChange={(e) => setNewDueDate(e.target.value)}
                    />
                  </div>
                  <div className="form-row">
                    <input
                      type="text"
                      value={newDetails}
                      onChange={(e) => setNewDetails(e.target.value)}
                      placeholder="Context, person, or link (optional)"
                    />
                    <select
                      value={newPriority}
                      onChange={(e) => setNewPriority(e.target.value as CommitmentPriority)}
                    >
                      <option value="high">High priority</option>
                      <option value="normal">Normal priority</option>
                      <option value="low">Low priority</option>
                    </select>
                    <select
                      value={newSource}
                      onChange={(e) => setNewSource(e.target.value as CommitmentSource)}
                    >
                      <option value="manual">Manual</option>
                      <option value="whatsapp">WhatsApp</option>
                      <option value="voice">Voice note</option>
                      <option value="screenshot">Screenshot</option>
                      <option value="calendar">Calendar</option>
                    </select>
                    <button type="submit" className="secondary-dark-button compact-btn" disabled={saving}>
                      <Plus size={14} /> Save
                    </button>
                  </div>
                </form>
              </section>

              <section className="inbox-card">
                <div className="card-heading">
                  <div>
                    <p className="eyebrow light-eyebrow">COMMITMENT LEDGER</p>
                    <h2>All tracked items ({filteredCommitments.length})</h2>
                  </div>
                  <div className="filter-pills">
                    {(['all', 'active', 'in_progress', 'snoozed', 'completed'] as const).map(
                      (tab) => (
                        <button
                          type="button"
                          key={tab}
                          className={'filter-pill' + (commitmentFilter === tab ? ' active' : '')}
                          onClick={() => setCommitmentFilter(tab)}
                        >
                          {tab.replace('_', ' ')}
                        </button>
                      )
                    )}
                  </div>
                </div>
                <div className="commitment-list">
                  {filteredCommitments.length ? (
                    filteredCommitments.map((c) => (
                      <div className="commitment-row" key={c.id}>
                        <button
                          type="button"
                          className={
                            'commitment-check ' +
                            c.priority +
                            (c.status === 'completed' ? ' is-done' : '')
                          }
                          disabled={saving}
                          onClick={() => void handleToggleCommitment(c)}
                        >
                          <Check size={14} />
                        </button>
                        <div className="commitment-copy">
                          <strong>{c.title}</strong>
                          <span>
                            <span className={'source-chip source-' + c.source}>
                              {SOURCE_LABELS[c.source]}
                            </span>
                            {c.details ? ` ${c.details}` : ' No details'} ·{' '}
                            {c.status.replace('_', ' ')}
                          </span>
                        </div>
                        <div className="commitment-due">{formatAgendaDue(c.due_at)}</div>
                        <div className="row-actions">
                          {c.status !== 'completed' && c.status !== 'in_progress' && (
                            <button
                              type="button"
                              className="mini-action-btn"
                              disabled={saving}
                              onClick={() =>
                                void runMutation(() =>
                                  updatePersonalCommitment(
                                    c.id,
                                    { status: 'in_progress' },
                                    `Started: ${c.title}`
                                  )
                                )
                              }
                            >
                              Start
                            </button>
                          )}
                          {c.status !== 'completed' && c.status !== 'snoozed' && (
                            <button
                              type="button"
                              className="mini-action-btn"
                              disabled={saving}
                              onClick={() =>
                                void runMutation(() =>
                                  updatePersonalCommitment(
                                    c.id,
                                    { status: 'snoozed' },
                                    `Snoozed: ${c.title}`,
                                    'automation'
                                  )
                                )
                              }
                            >
                              Snooze
                            </button>
                          )}
                          <button
                            type="button"
                            className="mini-action-btn danger"
                            disabled={saving}
                            onClick={() =>
                              void runMutation(() => deletePersonalCommitment(c.id, c.title))
                            }
                          >
                            <Trash2 size={13} />
                          </button>
                        </div>
                      </div>
                    ))
                  ) : (
                    <div className="empty-state">
                      <ListChecks size={18} />
                      <strong>No commitments in this view.</strong>
                      <span>Add a commitment above to track it in Supabase.</span>
                    </div>
                  )}
                </div>
              </section>
            </div>
          )}

          {activeModule === 'calendar' && (
            <div className="module-stack">
              <section className="inbox-card">
                <div className="card-heading">
                  <div>
                    <p className="eyebrow light-eyebrow">SMART SCHEDULING</p>
                    <h2>Schedule event with conflict detection</h2>
                  </div>
                  <button
                    type="button"
                    className="mini-action-btn"
                    disabled={saving}
                    onClick={() => void handleStartGoogleOAuth()}
                  >
                    Connect Google Calendar
                  </button>
                </div>
                <form className="module-form" onSubmit={(e) => void handleScheduleEvent(e)}>
                  <div className="form-row">
                    <input
                      type="text"
                      value={eventTitle}
                      onChange={(e) => setEventTitle(e.target.value)}
                      placeholder="Meeting or focus block title"
                      required
                    />
                    <input
                      type="datetime-local"
                      value={eventStart}
                      onChange={(e) => setEventStart(e.target.value)}
                      required
                    />
                    <button type="submit" className="secondary-dark-button compact-btn" disabled={saving}>
                      <Plus size={14} /> Schedule
                    </button>
                  </div>
                </form>
              </section>

              <div className="workspace-grid">
                <section className="inbox-card">
                  <div className="card-heading">
                    <div>
                      <p className="eyebrow light-eyebrow">SCHEDULED DEADLINES &amp; EVENTS</p>
                      <h2>
                        {scheduledCommitments.length + extended.calendarEvents.length} scheduled items
                      </h2>
                    </div>
                  </div>
                  <div className="commitment-list">
                    {extended.calendarEvents.map((ev) => (
                      <div className="commitment-row" key={ev.id}>
                        <div className={'commitment-check ' + (ev.has_conflict ? 'high' : 'low')}>
                          <CalendarDays size={14} />
                        </div>
                        <div className="commitment-copy">
                          <strong>{ev.title}</strong>
                          <span>
                            {ev.source}
                            {ev.has_conflict ? ' · Conflict detected' : ''}
                          </span>
                        </div>
                        <div className="commitment-due">{formatDueDate(ev.start_at)}</div>
                      </div>
                    ))}
                    {scheduledCommitments.map((c) => (
                      <div className="commitment-row" key={c.id}>
                        <div className={'commitment-check ' + c.priority}>
                          <Clock3 size={14} />
                        </div>
                        <div className="commitment-copy">
                          <strong>{c.title}</strong>
                          <span>
                            {c.priority} priority · {c.status.replace('_', ' ')}
                          </span>
                        </div>
                        <div className="commitment-due">{formatDueDate(c.due_at)}</div>
                        <button
                          type="button"
                          className="mini-action-btn"
                          disabled={saving}
                          onClick={() => {
                            const nextDay = new Date(
                              (c.due_at ? new Date(c.due_at).getTime() : Date.now()) +
                                24 * 3_600_000
                            ).toISOString();
                            void runMutation(() =>
                              updatePersonalCommitment(
                                c.id,
                                { due_at: nextDay },
                                `Rescheduled "${c.title}" +1 day`,
                                'calendar'
                              )
                            );
                          }}
                        >
                          +1 day
                        </button>
                      </div>
                    ))}
                    {scheduledCommitments.length === 0 && extended.calendarEvents.length === 0 && (
                      <div className="empty-state">
                        <CalendarDays size={18} />
                        <strong>No dated deadlines or events yet.</strong>
                      </div>
                    )}
                  </div>
                </section>

                <section className="inbox-card">
                  <div className="card-heading">
                    <div>
                      <p className="eyebrow light-eyebrow">UNSCHEDULED BACKLOG</p>
                      <h2>Needs a time slot ({unscheduledCommitments.length})</h2>
                    </div>
                  </div>
                  <div className="commitment-list">
                    {unscheduledCommitments.length ? (
                      unscheduledCommitments.map((c) => (
                        <div className="commitment-row" key={c.id}>
                          <div className="commitment-copy">
                            <strong>{c.title}</strong>
                            <span>No deadline assigned yet</span>
                          </div>
                          <button
                            type="button"
                            className="mini-action-btn"
                            disabled={saving}
                            onClick={() => {
                              const tomorrow = new Date(Date.now() + 24 * 3_600_000).toISOString();
                              void runMutation(() =>
                                updatePersonalCommitment(
                                  c.id,
                                  { due_at: tomorrow },
                                  `Scheduled "${c.title}" for tomorrow`,
                                  'calendar'
                                )
                              );
                            }}
                          >
                            Schedule tomorrow
                          </button>
                        </div>
                      ))
                    ) : (
                      <div className="empty-state compact">
                        <CheckCircle2 size={18} />
                        <span>All active commitments have target dates.</span>
                      </div>
                    )}
                  </div>
                </section>
              </div>
            </div>
          )}

          {activeModule === 'goals' && (
            <div className="module-stack">
              <section className="inbox-card">
                <div className="card-heading">
                  <div>
                    <p className="eyebrow light-eyebrow">NEW GOAL OR HABIT</p>
                    <h2>Define what Jarvis should protect</h2>
                  </div>
                </div>
                <form className="module-form" onSubmit={(e) => void handleAddGoal(e)}>
                  <div className="form-row">
                    <input
                      type="text"
                      value={goalTitle}
                      onChange={(e) => setGoalTitle(e.target.value)}
                      placeholder="Goal or habit title"
                      required
                    />
                    <select
                      value={goalTimeframe}
                      onChange={(e) => setGoalTimeframe(e.target.value as GoalTimeframe)}
                    >
                      <option value="this_week">This week</option>
                      <option value="this_month">This month</option>
                      <option value="this_quarter">This quarter</option>
                      <option value="this_year">This year</option>
                    </select>
                    <button type="submit" className="secondary-dark-button compact-btn" disabled={saving}>
                      <Plus size={14} /> Add goal
                    </button>
                  </div>
                  <input
                    type="text"
                    value={goalDetails}
                    onChange={(e) => setGoalDetails(e.target.value)}
                    placeholder="Why this matters or weekly cadence (optional)"
                  />
                </form>
              </section>

              <section className="inbox-card">
                <div className="card-heading">
                  <div>
                    <p className="eyebrow light-eyebrow">ACTIVE MOMENTUM</p>
                    <h2>Goals &amp; habits ({goals.length})</h2>
                  </div>
                </div>
                <div className="commitment-list">
                  {goals.length ? (
                    goals.map((g) => (
                      <div className="goal-row" key={g.id}>
                        <div className="goal-row-head">
                          <div>
                            <strong>{g.title}</strong>
                            <span>
                              {g.details ?? g.timeframe.replace('_', ' ')} · {g.status}
                            </span>
                          </div>
                          <div className="row-actions">
                            <button
                              type="button"
                              className="mini-action-btn"
                              disabled={saving}
                              onClick={() => void handleAdjustGoal(g, -10)}
                            >
                              -10%
                            </button>
                            <button
                              type="button"
                              className="mini-action-btn"
                              disabled={saving}
                              onClick={() => void handleAdjustGoal(g, 10)}
                            >
                              +10%
                            </button>
                            <button
                              type="button"
                              className="mini-action-btn danger"
                              disabled={saving}
                              onClick={() => void runMutation(() => deletePersonalGoal(g.id, g.title))}
                            >
                              <Trash2 size={13} />
                            </button>
                          </div>
                        </div>
                        <div className="weekly-progress compact-progress">
                          <div>
                            <span>{g.timeframe.replace('_', ' ')}</span>
                            <strong>{g.progress}%</strong>
                          </div>
                          <div className="progress-track">
                            <span style={{ width: `${g.progress}%` }} />
                          </div>
                        </div>
                      </div>
                    ))
                  ) : (
                    <div className="empty-state">
                      <Target size={18} />
                      <strong>No goals saved yet.</strong>
                    </div>
                  )}
                </div>
              </section>
            </div>
          )}

          {activeModule === 'opportunity' && (
            <div className="module-stack">
              <section className="inbox-card">
                <div className="card-heading">
                  <div>
                    <p className="eyebrow light-eyebrow">LIVE WEB SEARCH (TAVILY / LINKUP)</p>
                    <h2>Discover hackathons, grants &amp; opportunities</h2>
                  </div>
                </div>
                <form className="quick-capture-form" onSubmit={(e) => void handleWebSearch(e)}>
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="e.g., AI agent hackathons 2027 open submissions"
                    disabled={saving}
                  />
                  <button type="submit" className="secondary-dark-button compact-btn" disabled={saving}>
                    <Search size={14} /> Search live
                  </button>
                </form>
              </section>

              <div className="workspace-grid">
                <section className="inbox-card">
                  <div className="card-heading">
                    <div>
                      <p className="eyebrow light-eyebrow">DISCOVERED OPPORTUNITIES</p>
                      <h2>Saved leads ({extended.opportunities.length})</h2>
                    </div>
                  </div>
                  <div className="commitment-list">
                    {extended.opportunities.length ? (
                      extended.opportunities.map((opp) => (
                        <div className="commitment-row" key={opp.id}>
                          <div className="commitment-check">
                            <Lightbulb size={14} />
                          </div>
                          <div className="commitment-copy">
                            <a href={opp.url} target="_blank" rel="noreferrer">
                              <strong>{opp.title}</strong>
                            </a>
                            <span>
                              {opp.source_provider} · {opp.summary ?? opp.url}
                            </span>
                          </div>
                          <div className="commitment-due">{opp.status}</div>
                        </div>
                      ))
                    ) : (
                      <div className="empty-state">
                        <Lightbulb size={18} />
                        <strong>No live search opportunities saved yet.</strong>
                        <span>Configure TAVILY_API_KEY or LINKUP_API_KEY to discover real links.</span>
                      </div>
                    )}
                  </div>
                </section>

                <section className="inbox-card">
                  <div className="card-heading">
                    <div>
                      <p className="eyebrow light-eyebrow">GOAL GAPS</p>
                      <h2>Goals needing momentum ({stalledGoals.length})</h2>
                    </div>
                  </div>
                  <div className="commitment-list">
                    {stalledGoals.length ? (
                      stalledGoals.map((g) => (
                        <div className="commitment-row" key={g.id}>
                          <div className="commitment-copy">
                            <strong>{g.title}</strong>
                            <span>Currently at {g.progress}%</span>
                          </div>
                          <button
                            type="button"
                            className="mini-action-btn"
                            disabled={saving}
                            onClick={() => void handleAdjustGoal(g, 15)}
                          >
                            Boost +15%
                          </button>
                        </div>
                      ))
                    ) : (
                      <div className="empty-state compact">
                        <Target size={18} />
                        <span>All active goals are at 50%+ momentum or none created yet.</span>
                      </div>
                    )}
                  </div>
                </section>
              </div>
            </div>
          )}

          {activeModule === 'second-brain' && (
            <div className="module-stack">
              <section className="inbox-card">
                <div className="card-heading">
                  <div>
                    <p className="eyebrow light-eyebrow">CAPTURE MEMORY</p>
                    <h2>Drop an idea, voice takeaway, or screenshot note</h2>
                  </div>
                </div>
                <form className="module-form" onSubmit={(e) => void handleAddNote(e)}>
                  <div className="form-row">
                    <input
                      type="text"
                      value={noteTitle}
                      onChange={(e) => setNoteTitle(e.target.value)}
                      placeholder="Memory title"
                      required
                    />
                    <select
                      value={noteType}
                      onChange={(e) => setNoteType(e.target.value as NoteType)}
                    >
                      <option value="idea">Idea</option>
                      <option value="promise">Promise</option>
                      <option value="voice">Voice note summary</option>
                      <option value="screenshot">Screenshot note</option>
                      <option value="context">Context</option>
                    </select>
                  </div>
                  <div className="form-row">
                    <input
                      type="text"
                      value={noteContent}
                      onChange={(e) => setNoteContent(e.target.value)}
                      placeholder="Details Jarvis should remember..."
                      required
                    />
                    <button type="submit" className="secondary-dark-button compact-btn" disabled={saving}>
                      <Plus size={14} /> Save memory
                    </button>
                  </div>
                </form>
              </section>

              <section className="inbox-card">
                <div className="card-heading">
                  <div>
                    <p className="eyebrow light-eyebrow">PERSISTENT MEMORY</p>
                    <h2>Saved Second Brain entries ({notes.length})</h2>
                  </div>
                </div>
                <div className="commitment-list">
                  {notes.length ? (
                    notes.map((note: PersonalNote) => (
                      <div className="commitment-row" key={note.id}>
                        <div className="commitment-check">
                          <Brain size={14} />
                        </div>
                        <div className="commitment-copy">
                          <strong>{note.title}</strong>
                          <span>
                            {note.content} · {note.note_type} · {formatActivityDate(note.created_at)}
                          </span>
                        </div>
                        <div className="row-actions">
                          {note.converted_commitment_id ? (
                            <span className="converted-pill">Converted</span>
                          ) : (
                            <button
                              type="button"
                              className="mini-action-btn"
                              disabled={saving}
                              onClick={() => void runMutation(() => promoteNoteToCommitment(note))}
                            >
                              Make commitment
                            </button>
                          )}
                          <button
                            type="button"
                            className="mini-action-btn danger"
                            disabled={saving}
                            onClick={() => void runMutation(() => deletePersonalNote(note.id))}
                          >
                            <Trash2 size={13} />
                          </button>
                        </div>
                      </div>
                    ))
                  ) : (
                    <div className="empty-state">
                      <Brain size={18} />
                      <strong>Your Second Brain is ready.</strong>
                    </div>
                  )}
                </div>
              </section>
            </div>
          )}

          {activeModule === 'conversations' && (
            <div className="module-stack">
              <div className="workspace-grid">
                <section className="inbox-card">
                  <div className="card-heading">
                    <div>
                      <p className="eyebrow light-eyebrow">KIPPS CRM SYNC &amp; STAGE</p>
                      <h2>Sync contact, tags, custom fields &amp; voice fallback</h2>
                    </div>
                    <button
                      type="button"
                      className="mini-action-btn"
                      disabled={saving}
                      onClick={() => void handleTestKipps()}
                    >
                      Test API key
                    </button>
                  </div>
                  <div className="module-form">
                    <div className="form-row">
                      <input
                        type="text"
                        value={crmPhone}
                        onChange={(e) => setCrmPhone(e.target.value)}
                        placeholder="Phone with country code (e.g., 919876543210)"
                      />
                      <select
                        value={crmStage}
                        onChange={(e) => setCrmStage(e.target.value as KippsContactStage)}
                      >
                        <option value="new">new</option>
                        <option value="onboarded">onboarded</option>
                        <option value="active">active</option>
                        <option value="follow_up_due">follow_up_due</option>
                        <option value="needs_attention">needs_attention</option>
                        <option value="completed">completed</option>
                        <option value="inactive">inactive</option>
                      </select>
                    </div>
                    <div className="form-row">
                      <input
                        type="text"
                        value={crmTags}
                        onChange={(e) => setCrmTags(e.target.value)}
                        placeholder="Tags (comma-separated)"
                      />
                      <button
                        type="button"
                        className="secondary-dark-button compact-btn"
                        disabled={saving}
                        onClick={() => void handleKippsSync('whatsapp')}
                      >
                        Sync CRM
                      </button>
                      <button
                        type="button"
                        className="mini-action-btn"
                        disabled={saving}
                        onClick={() => void handleKippsSync('voice_fallback')}
                      >
                        <PhoneCall size={12} /> Voice fallback
                      </button>
                    </div>
                    {extended.kippsContact && (
                      <p className="field-hint">
                        Last sync: <strong>{extended.kippsContact.last_sync_status}</strong> · Stage:{' '}
                        <strong>{extended.kippsContact.stage}</strong>
                        {extended.kippsContact.last_sync_error
                          ? ` (${extended.kippsContact.last_sync_error})`
                          : ''}
                      </p>
                    )}
                  </div>
                </section>

                <section className="case-card weekly-card">
                  <div className="case-top">
                    <div className="case-icon">
                      <MessageCircle size={20} />
                    </div>
                    <div>
                      <p className="eyebrow light-eyebrow">WHATSAPP LINK</p>
                      <h2>
                        {extended.whatsappLink?.status === 'verified'
                          ? `Linked (+${extended.whatsappLink.phone_e164})`
                          : 'Not verified yet'}
                      </h2>
                    </div>
                  </div>
                  <p>
                    {extended.whatsappLink?.verification_code
                      ? `Send "LINK ${extended.whatsappLink.verification_code}" to JARVIS on WhatsApp to verify ownership.`
                      : 'Generate a 6-digit code to securely map your WhatsApp sender metadata to this account.'}
                  </p>
                  <div className="row-actions">
                    <button
                      type="button"
                      className="secondary-dark-button compact-btn"
                      disabled={saving}
                      onClick={() => void handleGenerateWaCode()}
                    >
                      Generate code
                    </button>
                    {kippsWhatsAppUrl && (
                      <a
                        className="outline-light-button"
                        href={kippsWhatsAppUrl}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Open WhatsApp <ArrowUpRight size={14} />
                      </a>
                    )}
                  </div>
                </section>
              </div>

              <section className="inbox-card">
                <div className="card-heading">
                  <div>
                    <p className="eyebrow light-eyebrow">GMAIL DRAFTING (REQUIRES APPROVAL)</p>
                    <h2>Draft email via Gmail API</h2>
                  </div>
                  <button
                    type="button"
                    className="mini-action-btn"
                    disabled={saving}
                    onClick={() => void handleStartGoogleOAuth()}
                  >
                    Connect Gmail
                  </button>
                </div>
                <form className="module-form" onSubmit={(e) => void handleDraftEmail(e)}>
                  <div className="form-row">
                    <input
                      type="email"
                      value={emailTo}
                      onChange={(e) => setEmailTo(e.target.value)}
                      placeholder="Recipient email"
                      required
                    />
                    <input
                      type="text"
                      value={emailSubject}
                      onChange={(e) => setEmailSubject(e.target.value)}
                      placeholder="Subject"
                      required
                    />
                  </div>
                  <div className="form-row">
                    <input
                      type="text"
                      value={emailBody}
                      onChange={(e) => setEmailBody(e.target.value)}
                      placeholder="Email body..."
                      required
                    />
                    <button type="submit" className="secondary-dark-button compact-btn" disabled={saving}>
                      <Mail size={14} /> Queue draft
                    </button>
                  </div>
                </form>
              </section>
            </div>
          )}

          {activeModule === 'followups' && (
            <div className="module-stack">
              <section className="inbox-card">
                <div className="card-heading">
                  <div>
                    <p className="eyebrow light-eyebrow">KIPPS WHATSAPP TEMPLATES</p>
                    <h2>Template approval status</h2>
                  </div>
                </div>
                <div className="commitment-list">
                  {KIPPS_TEMPLATES.map((tpl) => (
                    <div className="commitment-row" key={tpl.name}>
                      <div className="commitment-check">
                        <Repeat2 size={14} />
                      </div>
                      <div className="commitment-copy">
                        <strong>{tpl.name}</strong>
                        <span>{tpl.purpose}</span>
                      </div>
                      <div className="commitment-due">{tpl.metaStatus}</div>
                    </div>
                  ))}
                </div>
              </section>

              <section className="inbox-card">
                <div className="card-heading">
                  <div>
                    <p className="eyebrow light-eyebrow">EXECUTION QUEUE</p>
                    <h2>
                      Scheduled follow-ups ({extended.followups.length}) · Active due ({followUpCandidates.length})
                    </h2>
                  </div>
                </div>
                <div className="commitment-list">
                  {extended.followups.map((f) => (
                    <div className="commitment-row" key={f.id}>
                      <div className="commitment-copy">
                        <strong>{f.template_name}</strong>
                        <span>
                          {f.status.replace(/_/g, ' ')}
                          {f.last_error ? ` · ${f.last_error}` : ''}
                        </span>
                      </div>
                      <div className="commitment-due">{formatDueDate(f.scheduled_for)}</div>
                    </div>
                  ))}
                  {followUpCandidates.map((c) => (
                    <div className="commitment-row" key={c.id}>
                      <div className={'commitment-check ' + c.priority}>
                        <Repeat2 size={14} />
                      </div>
                      <div className="commitment-copy">
                        <strong>{c.title}</strong>
                        <span>
                          Status: {c.status.replace('_', ' ')} · Due {formatDueDate(c.due_at)}
                        </span>
                      </div>
                      <div className="row-actions">
                        <button
                          type="button"
                          className="mini-action-btn"
                          disabled={saving}
                          onClick={() => {
                            const nextSlot = new Date(Date.now() + 24 * 3_600_000).toISOString();
                            void runMutation(() =>
                              updatePersonalCommitment(
                                c.id,
                                { status: 'planned', due_at: nextSlot },
                                `Follow-up rescheduled "${c.title}" for tomorrow`,
                                'automation'
                              )
                            );
                          }}
                        >
                          Propose +24h
                        </button>
                        <button
                          type="button"
                          className="mini-action-btn"
                          disabled={saving}
                          onClick={() => void handleToggleCommitment(c)}
                        >
                          Resolve
                        </button>
                      </div>
                    </div>
                  ))}
                  {extended.followups.length === 0 && followUpCandidates.length === 0 && (
                    <div className="empty-state">
                      <Repeat2 size={18} />
                      <strong>No follow-ups queued right now.</strong>
                    </div>
                  )}
                </div>
              </section>
            </div>
          )}

          {activeModule === 'approvals' && (
            <section className="inbox-card">
              <div className="card-heading">
                <div>
                  <p className="eyebrow light-eyebrow">HUMAN IN THE LOOP</p>
                  <h2>
                    Pending approvals ({pendingApprovalsCount}) · Priority items ({approvalCandidates.length})
                  </h2>
                </div>
              </div>
              <div className="commitment-list">
                {extended.approvals.map((a) => (
                  <div className="commitment-row" key={a.id}>
                    <div className="commitment-check high">
                      <BellRing size={14} />
                    </div>
                    <div className="commitment-copy">
                      <strong>{a.title}</strong>
                      <span>
                        {a.action_type.replace(/_/g, ' ')} · {a.status}
                        {a.summary ? ` · ${a.summary}` : ''}
                        {a.error_message ? ` · Error: ${a.error_message}` : ''}
                      </span>
                    </div>
                    {a.status === 'pending' && (
                      <div className="row-actions">
                        <button
                          type="button"
                          className="mini-action-btn"
                          disabled={saving}
                          onClick={() => void handleApprovalDecision(a.id, 'approve')}
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          className="mini-action-btn danger"
                          disabled={saving}
                          onClick={() => void handleApprovalDecision(a.id, 'reject')}
                        >
                          Reject
                        </button>
                      </div>
                    )}
                  </div>
                ))}
                {approvalCandidates.map((c) => (
                  <div className="commitment-row" key={c.id}>
                    <div className={'commitment-check ' + c.priority}>
                      <ListChecks size={14} />
                    </div>
                    <div className="commitment-copy">
                      <strong>{c.title}</strong>
                      <span>
                        {c.priority} priority · {c.status.replace('_', ' ')} ·{' '}
                        {formatDueDate(c.due_at)}
                      </span>
                    </div>
                    <button
                      type="button"
                      className="mini-action-btn"
                      disabled={saving}
                      onClick={() => void handleToggleCommitment(c)}
                    >
                      Complete
                    </button>
                  </div>
                ))}
                {extended.approvals.length === 0 && approvalCandidates.length === 0 && (
                  <div className="empty-state">
                    <BellRing size={18} />
                    <strong>Nothing waiting for approval.</strong>
                  </div>
                )}
              </div>
            </section>
          )}

          {activeModule === 'analytics' && (
            <div className="module-stack">
              <div className="metric-grid">
                <article className="metric-card">
                  <div className="metric-icon metric-blue">
                    <ListChecks size={18} />
                  </div>
                  <span>Completion rate</span>
                  <strong>{completionProgress}%</strong>
                  <small>
                    {completedCommitments.length} of {commitments.length} commitments done
                  </small>
                </article>
                <article className="metric-card">
                  <div className="metric-icon metric-green">
                    <Target size={18} />
                  </div>
                  <span>Average goal progress</span>
                  <strong>{averageGoalProgress}%</strong>
                  <small>{goals.length} goals stored in Supabase</small>
                </article>
                <article className="metric-card">
                  <div className="metric-icon metric-orange">
                    <Brain size={18} />
                  </div>
                  <span>Memory &amp; events</span>
                  <strong>{notes.length + activities.length}</strong>
                  <small>
                    {notes.length} notes · {activities.length} timeline events
                  </small>
                </article>
              </div>
              <section className="inbox-card">
                <div className="card-heading">
                  <div>
                    <p className="eyebrow light-eyebrow">CAPTURE SOURCES</p>
                    <h2>Where your commitments originate</h2>
                  </div>
                </div>
                <div className="commitment-list">
                  {sourceBreakdown.length ? (
                    sourceBreakdown.map(([source, count]) => (
                      <div className="commitment-row" key={source}>
                        <div className="commitment-copy">
                          <strong className="capitalize-label">{source}</strong>
                          <span>{count} recorded commitments</span>
                        </div>
                        <div className="commitment-due">
                          {Math.round((count / commitments.length) * 100)}%
                        </div>
                      </div>
                    ))
                  ) : (
                    <div className="empty-state compact">
                      <BarChart3 size={18} />
                      <span>Analytics populate automatically from your real Supabase records.</span>
                    </div>
                  )}
                </div>
              </section>
            </div>
          )}

          {activeModule === 'timeline' && (
            <section className="inbox-card">
              <div className="card-heading">
                <div>
                  <p className="eyebrow light-eyebrow">APPEND-ONLY LOG</p>
                  <h2>Activity timeline ({filteredActivities.length})</h2>
                </div>
                <div className="filter-pills">
                  {(['all', 'commitment', 'calendar', 'goal', 'automation', 'conversation', 'integration'] as const).map(
                    (cat) => (
                      <button
                        type="button"
                        key={cat}
                        className={'filter-pill' + (timelineFilter === cat ? ' active' : '')}
                        onClick={() => setTimelineFilter(cat)}
                      >
                        {cat}
                      </button>
                    )
                  )}
                </div>
              </div>
              <div className="activity-list">
                {filteredActivities.length ? (
                  filteredActivities.map((activity) => (
                    <div className="activity-row" key={activity.id}>
                      <div className="activity-dot" />
                      <div>
                        <strong>{activity.title}</strong>
                        <span>
                          <span className={'source-chip source-' + activity.category}>
                            {ACTIVITY_LABELS[activity.category]}
                          </span>
                          {activity.details ? ` ${activity.details} · ` : ' '}
                          {formatRelativeTime(activity.created_at)}
                        </span>
                      </div>
                    </div>
                  ))
                ) : (
                  <div className="empty-state compact">
                    <Clock3 size={18} />
                    <span>No activity events logged in this category yet.</span>
                  </div>
                )}
              </div>
            </section>
          )}

          {activeModule === 'integrations' && (
            <section className="inbox-card">
              <div className="card-heading">
                <div>
                  <p className="eyebrow light-eyebrow">EXTERNAL CONNECTIONS</p>
                  <h2>Integration status</h2>
                </div>
                <div className="row-actions">
                  <button
                    type="button"
                    className="mini-action-btn"
                    disabled={saving}
                    onClick={() => void handleTestKipps()}
                  >
                    Test Kipps API
                  </button>
                  <button
                    type="button"
                    className="mini-action-btn"
                    disabled={saving}
                    onClick={() => void handleStartGoogleOAuth()}
                  >
                    Connect Google
                  </button>
                </div>
              </div>
              <div className="commitment-list">
                <div className="commitment-row">
                  <div className="commitment-copy">
                    <strong>Supabase Auth, Postgres &amp; Realtime</strong>
                    <span>
                      {isSupabaseConfigured
                        ? 'Connected · Row Level Security active for your account.'
                        : 'Not configured in .env'}
                    </span>
                  </div>
                  <div className="commitment-due">
                    {isSupabaseConfigured ? 'Connected' : 'Pending'}
                  </div>
                </div>
                <div className="commitment-row">
                  <div className="commitment-copy">
                    <strong>Kipps WhatsApp Widget &amp; Entry Point</strong>
                    <span>
                      {kippsWhatsAppUrl || 'Not configured'}
                    </span>
                  </div>
                  <div className="commitment-due">
                    {kippsWhatsAppUrl ? 'Widget live' : 'Pending'}
                  </div>
                </div>
                <div className="commitment-row">
                  <div className="commitment-copy">
                    <strong>Kipps Developer API &amp; Workflow Webhook</strong>
                    <span>
                      {getStatusForProvider('kipps_whatsapp')?.connected
                        ? 'Verified via https://backend.kipps.ai/test/'
                        : 'Requires KIPPS_API_KEY & KIPPS_WORKFLOW_WEBHOOK_URL in Supabase secrets'}
                    </span>
                  </div>
                  <div className="commitment-due">
                    {getStatusForProvider('kipps_whatsapp')?.connected ? 'Verified' : 'Needs key'}
                  </div>
                </div>
                <div className="commitment-row">
                  <div className="commitment-copy">
                    <strong>Google Calendar &amp; Gmail (per-user OAuth)</strong>
                    <span>
                      {getStatusForProvider('google_calendar')?.connected
                        ? `Connected as ${getStatusForProvider('google_calendar')?.account_label ?? 'Google user'}`
                        : 'Requires GOOGLE_CLIENT_ID & GOOGLE_CLIENT_SECRET in Supabase secrets'}
                    </span>
                  </div>
                  <div className="commitment-due">
                    {getStatusForProvider('google_calendar')?.connected ? 'Connected' : 'Needs OAuth'}
                  </div>
                </div>
                <div className="commitment-row">
                  <div className="commitment-copy">
                    <strong>Live Web Search (Tavily / Linkup)</strong>
                    <span>Requires TAVILY_API_KEY or LINKUP_API_KEY in Supabase secrets</span>
                  </div>
                  <div className="commitment-due">Needs key</div>
                </div>
              </div>
            </section>
          )}

          {activeModule === 'settings' && (
            <div className="workspace-grid">
              <section className="inbox-card">
                <div className="card-heading">
                  <div>
                    <p className="eyebrow light-eyebrow">ACCOUNT &amp; PRIVACY</p>
                    <h2>Workspace preferences</h2>
                  </div>
                </div>
                <div className="commitment-list">
                  <div className="commitment-row">
                    <div className="commitment-copy">
                      <strong>Signed-in email</strong>
                      <span>{user.email ?? 'Authenticated user'}</span>
                    </div>
                  </div>
                  <div className="commitment-row">
                    <div className="commitment-copy">
                      <strong>WhatsApp Link</strong>
                      <span>
                        {extended.whatsappLink?.status === 'verified'
                          ? `Verified: +${extended.whatsappLink.phone_e164}`
                          : extended.whatsappLink?.verification_code
                            ? `Pending code: LINK ${extended.whatsappLink.verification_code}`
                            : 'Not linked yet'}
                      </span>
                    </div>
                    <button
                      type="button"
                      className="mini-action-btn"
                      disabled={saving}
                      onClick={() => void handleGenerateWaCode()}
                    >
                      Generate code
                    </button>
                  </div>
                  <div className="commitment-row">
                    <div className="commitment-copy">
                      <strong>Data ownership &amp; RLS</strong>
                      <span>
                        All user rows are isolated by <code>owner_id = (select auth.uid())</code>.
                        OAuth tokens are encrypted server-side in <code>oauth_connections</code>.
                      </span>
                    </div>
                  </div>
                </div>
              </section>

              <section className="case-card weekly-card">
                <div className="case-top">
                  <div className="case-icon">
                    <Settings2 size={20} />
                  </div>
                  <div>
                    <p className="eyebrow light-eyebrow">WORKSPACE ACTIONS</p>
                    <h2>Starter plan &amp; session</h2>
                  </div>
                </div>
                <p>
                  Seed sample commitments, goals, and Second Brain notes into Supabase to test the
                  dashboard, or sign out.
                </p>
                <div className="row-actions">
                  <button
                    type="button"
                    className="secondary-dark-button"
                    disabled={saving}
                    onClick={() => void runMutation(() => seedStarterPersonalData())}
                  >
                    <Sparkles size={15} /> Seed starter plan
                  </button>
                  <button
                    type="button"
                    className="outline-light-button"
                    onClick={() => {
                      void logPersonalActivity('integration', 'Signed out of session').catch(
                        () => undefined
                      );
                      void onSignOut();
                    }}
                  >
                    <LogOut size={15} /> Sign out
                  </button>
                </div>
              </section>
            </div>
          )}
        </div>
      </div>
    </main>
  );
}
