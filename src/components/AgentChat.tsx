import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { Bot, CalendarCheck, CalendarPlus, Check, CircleAlert, Copy, ExternalLink, Mail, Pencil, RefreshCw, Search, Send, Trash2, User as UserIcon } from 'lucide-react';
import {
  fetchDiagnostics,
  loadAgentSession,
  loadAgentSessionById,
  loadAgentSessions,
  completeAgentTask,
  deleteAgentSession,
  decideEmailApproval,
  renameAgentSession,
  saveDiscoveredOpportunity,
  sendAgentMessage,
  type AgentChatMessage,
  type AgentDiagnostics,
  type AgentMessageResult,
  type AgentSessionSummary,
} from '@/lib/jarvisEngine';

type ChatTurn = {
  role: 'user' | 'assistant';
  content: string;
  timestamp: string;
  status?: string;
  tools?: string[];
  error?: boolean;
  outcomes?: AgentMessageResult['outcomes'];
};

const timeLabel = (value: string): string => {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return '';
  return new Intl.DateTimeFormat('en-IN', { hour: 'numeric', minute: '2-digit' }).format(parsed);
};

const sessionDateGroup = (value?: string): string => {
  if (!value) return 'Earlier';
  const date = new Date(value);
  const now = new Date();
  const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const age = Math.floor((day(now) - day(date)) / 86_400_000);
  return age <= 0 ? 'Today' : age === 1 ? 'Yesterday' : age <= 7 ? 'Previous 7 days' : 'Earlier';
};

const toTurns = (messages: AgentChatMessage[]): ChatTurn[] =>
  messages.map((message) => ({
    role: message.role,
    content: message.content,
    timestamp: message.timestamp,
    outcomes: message.outcomes,
  }));

const renderMarkdown = (content: string) => content.split(/(```[\s\S]*?```)/g).map((block, blockIndex) => {
  if (block.startsWith('```') && block.endsWith('```')) {
    const code = block.replace(/^```[^\n]*\n?/, '').replace(/```$/, '');
    return <pre className="chat-code" key={`code-${blockIndex}`}><code>{code}</code></pre>;
  }
  return block.split('\n').map((line, lineIndex) => <p key={`${blockIndex}-${lineIndex}`}>{line.split(/(\*\*[^*]+\*\*|`[^`]+`|https?:\/\/[^\s]+)/g).map((part, partIndex) => {
    if (part.startsWith('**') && part.endsWith('**')) return <strong key={partIndex}>{part.slice(2, -2)}</strong>;
    if (part.startsWith('`') && part.endsWith('`')) return <code key={partIndex}>{part.slice(1, -1)}</code>;
    if (/^https?:\/\//.test(part)) {
      const url = part.replace(/[.,!?;:]$/, '');
      const trailing = part.slice(url.length);
      return <span key={partIndex}><a href={url} target="_blank" rel="noreferrer">{url}</a>{trailing}</span>;
    }
    return part;
  })}</p>);
});

/**
 * The dashboard chat. Every turn is a real POST to the FastAPI orchestrator and
 * the transcript is read back from the backend, so a refresh keeps it.
 */
export function AgentChat({ onActionComplete, greetingName, voiceControl, onNavigate }: { onActionComplete: () => Promise<void> | void; greetingName?: string; voiceControl?: ReactNode; onNavigate: (page: string) => void }) {
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [input, setInput] = useState('');
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [diagnostics, setDiagnostics] = useState<AgentDiagnostics | null>(null);
  const [sessions, setSessions] = useState<AgentSessionSummary[]>([]);
  const [sessionQuery, setSessionQuery] = useState('');
  const [completedTaskIds, setCompletedTaskIds] = useState<string[]>([]);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [copiedIndex, setCopiedIndex] = useState<number | null>(null);
  const [savedOpportunityUrls, setSavedOpportunityUrls] = useState<string[]>([]);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const stickToBottom = useRef(true);

  const timezone = useMemo(
    () => Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Kolkata',
    []
  );

  const refreshHistory = useCallback(async () => {
    setLoading(true);
    const [history, diag, sessionList] = await Promise.all([loadAgentSession(), fetchDiagnostics(), loadAgentSessions()]);
    if (sessionList.ok) setSessions(sessionList.sessions);
    if (history.ok) {
      setSessionId(history.sessionId ?? null);
      setTurns(toTurns(history.messages ?? []));
      setError(null);
    } else {
      setError(history.error ?? 'Could not load the conversation.');
    }
    setDiagnostics(diag);
    setLoading(false);
  }, []);

  useEffect(() => {
    void refreshHistory();
  }, [refreshHistory]);

  useEffect(() => {
    if (scrollRef.current && stickToBottom.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [turns, sending]);

  const handleSend = async (event: FormEvent) => {
    event.preventDefault();
    const text = input.trim();
    if (!text || sending) return;

    const sentAt = new Date().toISOString();
    setTurns((prev) => [...prev, { role: 'user', content: text, timestamp: sentAt }]);
    setInput('');
    setSending(true);
    setError(null);

    const result = await sendAgentMessage({ message: text, session_id: sessionId, timezone });

    if (!result.ok) {
      setTurns((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: result.error ?? 'The backend did not answer.',
          timestamp: new Date().toISOString(),
          error: true,
        },
      ]);
      setError(result.error ?? 'The backend did not answer.');
      setSending(false);
      return;
    }

    setSessionId(result.session_id ?? sessionId);
    setTurns((prev) => [
      ...prev,
      {
        role: 'assistant',
        content: result.reply ?? '',
        timestamp: new Date().toISOString(),
        status: result.status,
        tools: (result.outcomes ?? []).map((o) => o.tool_name),
        outcomes: result.outcomes ?? [],
      },
    ]);
    setSending(false);
    const updatedSessions = await loadAgentSessions();
    if (updatedSessions.ok) setSessions(updatedSessions.sessions);

    // Successful actions must show up in the dashboard immediately.
    await onActionComplete();
  };

  const startNewConversation = () => {
    setSessionId(null);
    setTurns([]);
    setError(null);
  };

  const openSession = async (id: string) => {
    if (sending) return;
    setLoading(true);
    const history = await loadAgentSessionById(id);
    if (history.ok) { setSessionId(history.sessionId ?? id); setTurns(toTurns(history.messages ?? [])); setError(null); }
    else setError(history.error ?? 'Could not load the conversation.');
    setLoading(false);
  };

  const renameSession = async (session: AgentSessionSummary) => {
    const title = window.prompt('Rename conversation', session.title ?? 'Conversation');
    if (title === null) return;
    const result = await renameAgentSession(session.session_id, title);
    if (!result.ok) setError(result.error ?? 'Could not rename conversation.');
    else setSessions((items) => items.map((item) => item.session_id === session.session_id ? { ...item, title: result.session?.title ?? title.trim() } : item));
  };

  const removeSession = async (session: AgentSessionSummary) => {
    if (!window.confirm(`Delete “${session.title || 'Conversation'}”? This cannot be undone.`)) return;
    const result = await deleteAgentSession(session.session_id);
    if (!result.ok) { setError(result.error ?? 'Could not delete conversation.'); return; }
    setSessions((items) => items.filter((item) => item.session_id !== session.session_id));
    if (sessionId === session.session_id) { setSessionId(null); setTurns([]); }
  };

  const completeTask = async (taskId: string) => {
    setBusyAction(taskId);
    const result = await completeAgentTask(taskId);
    setBusyAction(null);
    if (result.ok) { setCompletedTaskIds((ids) => [...ids, taskId]); await onActionComplete(); }
    else setError(result.error ?? 'Could not complete task.');
  };

  const approveEmail = async (outcome: NonNullable<ChatTurn['outcomes']>[number]) => {
    const draft = outcome.data?.draft as Record<string, unknown> | undefined;
    const draftId = typeof draft?.id === 'string' ? draft.id : null;
    if (!draftId || !outcome.approval_id) { setError('Email approval details are missing. Open Notifications and approvals to review it.'); onNavigate('approvals'); return; }
    setBusyAction(draftId);
    const result = await decideEmailApproval({ approval_id: outcome.approval_id, draft_id: draftId, decision: 'approve' });
    setBusyAction(null);
    if (!result.ok) setError(result.error ?? 'Email approval failed.');
    else { setError(null); await onActionComplete(); }
  };

  const saveOpportunity = async (hit: Record<string, unknown>, outcome: NonNullable<ChatTurn['outcomes']>[number]) => {
    const url = typeof hit.source_url === 'string' ? hit.source_url : '';
    const title = typeof hit.title === 'string' ? hit.title : '';
    if (!url.startsWith('https://') || !title) return;
    setBusyAction(url);
    const result = await saveDiscoveredOpportunity({
      title,
      summary: typeof hit.description === 'string' ? hit.description : '',
      url,
      source_provider: outcome.data?.provider_used === 'linkup' ? 'linkup' : 'tavily',
      category: typeof hit.category === 'string' ? hit.category : 'general',
      deadline_at: typeof hit.registration_deadline === 'string' && hit.registration_deadline !== 'unknown' ? hit.registration_deadline : null,
    });
    setBusyAction(null);
    if (!result.ok) setError(result.error ?? 'Could not save opportunity.');
    else { setSavedOpportunityUrls((items) => [...items, url]); setError(null); await onActionComplete(); }
  };

  const actionCard = (outcome: NonNullable<ChatTurn['outcomes']>[number], index: number) => {
    const data = outcome.data ?? {};
    const item = (data.task ?? data.event ?? data.draft) as Record<string, unknown> | undefined;
    const title = typeof item?.title === 'string' ? item.title : typeof item?.subject === 'string' ? item.subject : outcome.summary;
    const taskId = typeof item?.id === 'string' ? item.id : '';
    const details = typeof item?.details === 'string' ? item.details : typeof item?.body === 'string' ? item.body : '';
    const date = typeof item?.due_at === 'string' ? item.due_at : typeof item?.start_at === 'string' ? item.start_at : '';
    const pending = outcome.status === 'pending_approval';
    const succeeded = outcome.status === 'succeeded';
    const webResults = Array.isArray(data.results) ? data.results as Array<Record<string, unknown>> : Array.isArray(data.opportunities) ? data.opportunities as Array<Record<string, unknown>> : [];
    return <article className="chat-action-card" key={`${outcome.tool_name}-${index}`}>
      <div className="chat-action-head"><span>{outcome.tool_name.replace('.', ' · ')}</span><span className={`chat-action-state ${outcome.status}`}>{outcome.status.replace('_', ' ')}</span></div>
      <strong>{title}</strong>
      {details && <p>{details}</p>}
      {date && <small>{new Date(date).toLocaleString()}</small>}
      {typeof item?.priority === 'string' && <small>Priority: {item.priority}</small>}
      {outcome.tool_name === 'calendar.create_event' && <small>{typeof item?.external_event_id === 'string' ? 'Synced to Google Calendar' : 'Saved in JARVIS Calendar'}</small>}
      {item?.follow_ups !== undefined && <small>Reminder: {JSON.stringify(item.follow_ups)}</small>}
      {outcome.tool_name.startsWith('email.') && typeof item?.to_email === 'string' && <small>To: {item.to_email}</small>}
      {webResults.slice(0, 4).map((hit, resultIndex) => {
        const url = typeof hit.url === 'string' ? hit.url : typeof hit.source_url === 'string' ? hit.source_url : typeof hit.registration_link === 'string' ? hit.registration_link : '';
        const label = typeof hit.title === 'string' ? hit.title : 'Open source';
        const description = typeof hit.snippet === 'string' ? hit.snippet : typeof hit.description === 'string' ? hit.description : '';
        return <div className="chat-action-result" key={`${url}-${resultIndex}`}><strong>{label}</strong>{description && <p>{description}</p>}{url.startsWith('https://') && <a href={url} target="_blank" rel="noreferrer">Open source <ExternalLink size={13} /></a>}{outcome.tool_name === 'web.discover_opportunities' && url.startsWith('https://') && <button type="button" disabled={Boolean(busyAction) || savedOpportunityUrls.includes(url)} onClick={() => void saveOpportunity(hit, outcome)}>{savedOpportunityUrls.includes(url) ? 'Saved' : 'Save opportunity'}</button>}</div>;
      })}
      <div className="chat-action-buttons">
        {outcome.tool_name === 'task.create' && succeeded && taskId && <button type="button" disabled={completedTaskIds.includes(taskId) || busyAction === taskId} onClick={() => void completeTask(taskId)}>{completedTaskIds.includes(taskId) ? <><Check size={14} /> Completed</> : 'Mark complete'}</button>}
        {outcome.tool_name === 'calendar.create_event' && succeeded && <button type="button" onClick={() => onNavigate('calendar')}>Open Calendar</button>}
        {outcome.tool_name.startsWith('email.') && pending && <button type="button" disabled={Boolean(busyAction)} onClick={() => void approveEmail(outcome)}>Approve and send</button>}
        {outcome.tool_name.startsWith('email.') && pending && <button type="button" disabled={Boolean(busyAction)} onClick={async () => { const draft = outcome.data?.draft as Record<string, unknown> | undefined; if (typeof draft?.id !== 'string' || !outcome.approval_id) return; setBusyAction(draft.id); const result = await decideEmailApproval({ approval_id: outcome.approval_id, draft_id: draft.id, decision: 'reject' }); setBusyAction(null); if (!result.ok) setError(result.error ?? 'Could not cancel draft.'); else { setError(null); await onActionComplete(); } }}>Cancel draft</button>}
        {outcome.tool_name.includes('opportunit') && webResults.length > 0 && <button type="button" onClick={() => onNavigate('opportunity')}>Open Opportunities</button>}
      </div>
    </article>;
  };

  const blocking = diagnostics?.blocking_issues ?? [];
  const warnings = import.meta.env.DEV ? diagnostics?.warnings ?? [] : [];

  return (
    <section className="inbox-card chat-card" id="jarvis-chat">
      <div className="card-heading">
        <div>
          <p className="eyebrow light-eyebrow">JARVIS CHAT</p>
          <h2>Tell Jarvis what you need</h2>
        </div>
        <button
          type="button"
          className="text-button"
          onClick={() => void refreshHistory()}
          disabled={loading || sending}
        >
          <RefreshCw size={14} /> {loading ? 'Loading' : 'Reload'}
        </button>
      </div>

      {blocking.length > 0 && (
        <div className="workspace-error chat-banner" role="alert">
          <CircleAlert size={16} />
          <span>
            Backend setup needs attention: {blocking.join(' ')} Chat still works for everything
            that does not need the missing piece.
          </span>
        </div>
      )}

      {warnings.length > 0 && (
        <div className="workspace-notice chat-banner" role="status">
          <CircleAlert size={16} />
          <span>{warnings.join(' ')}</span>
        </div>
      )}

      <div className="chat-transcript" ref={scrollRef} onScroll={(event) => { const node = event.currentTarget; stickToBottom.current = node.scrollHeight - node.scrollTop - node.clientHeight < 100; }}>
        {turns.length === 0 && !loading && (
          <div className="chat-empty">
            <span className="chat-home-mark"><Bot size={23} /></span>
            <strong>What’s on your mind{greetingName ? `, ${greetingName}` : ''}?</strong>
            <span>Let’s get things done.</span>
            <div className="chat-suggestions">
              {[
                { label: 'Plan my day', icon: CalendarCheck, prompt: 'Help me plan my day.' },
                { label: 'Find opportunities', icon: Search, prompt: 'Find opportunities relevant to me.' },
                { label: 'Schedule a meeting', icon: CalendarPlus, prompt: 'Help me schedule a meeting.' },
                { label: 'Draft an email', icon: Mail, prompt: 'Help me draft an email.' },
              ].map(({ label, icon: Icon, prompt }) => <button type="button" key={label} onClick={() => setInput(prompt)}><Icon size={18} /><span>{label}</span></button>)}
            </div>
          </div>
        )}
        {turns.map((turn, index) => (
          <div className={'chat-turn chat-turn-' + turn.role + (turn.error ? ' chat-turn-error' : '')} key={`${turn.timestamp}-${index}`}>
            <span className="chat-avatar-sm">
              {turn.role === 'user' ? <UserIcon size={13} /> : <Bot size={13} />}
            </span>
            <div className="chat-bubble">
              <div className="chat-markdown">{renderMarkdown(turn.content)}</div>
              {(turn.outcomes ?? []).map((outcome, actionIndex) => actionCard(outcome, actionIndex))}
              <div className="chat-meta">
                <time>{timeLabel(turn.timestamp)}</time>
                {turn.status && <span className="chat-pill">{turn.status.replace('_', ' ')}</span>}
                {(turn.tools ?? []).map((tool) => (
                  <span className="chat-pill chat-pill-tool" key={tool}>
                    {tool}
                  </span>
                ))}
                {turn.role === 'assistant' && <button type="button" className="chat-copy-button" aria-label="Copy response" onClick={() => { void navigator.clipboard.writeText(turn.content).then(() => { setCopiedIndex(index); window.setTimeout(() => setCopiedIndex(null), 1200); }).catch(() => setError('Clipboard access is unavailable.')); }}>{copiedIndex === index ? <Check size={13} /> : <Copy size={13} />}</button>}
              </div>
            </div>
          </div>
        ))}
        {sending && (
          <div className="chat-turn chat-turn-assistant">
            <span className="chat-avatar-sm">
              <Bot size={13} />
            </span>
            <div className="chat-bubble chat-bubble-pending">
              <p>Working on it…</p>
            </div>
          </div>
        )}
      </div>

      <form className="quick-capture-form chat-form" onSubmit={(e) => void handleSend(e)}>
        <textarea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask Jarvis anything…"
          disabled={sending || loading}
          aria-label="Message JARVIS"
          rows={2}
          onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); event.currentTarget.form?.requestSubmit(); } }}
        />
        <div className="chat-composer-actions"><span className="chat-composer-left" /><span>{voiceControl}<button type="submit" className="chat-send-button" disabled={sending || loading || !input.trim()} aria-label="Send message"><Send size={17} /></button></span></div>
      </form>

      {sessions.length > 0 && <nav className="chat-recent" aria-label="Recent chats"><span>RECENT CHATS</span><input type="search" value={sessionQuery} onChange={(event) => setSessionQuery(event.target.value)} placeholder="Search conversations" aria-label="Search conversations" />{sessions.filter((session) => `${session.title ?? ''} ${session.messages?.find((message) => message.role === 'user')?.content ?? ''}`.toLowerCase().includes(sessionQuery.toLowerCase())).map((session, index, filtered) => {
        const title = session.title || session.messages?.find((message) => message.role === 'user')?.content?.trim().replace(/\s+/g, ' ') || 'Conversation';
        const group = sessionDateGroup(session.updated_at);
        const previousGroup = index ? sessionDateGroup(filtered[index - 1].updated_at) : null;
        return <div key={session.session_id}>{group !== previousGroup && <small className="chat-recent-group">{group}</small>}<div className="chat-session-row"><button type="button" className="chat-session-title" onClick={() => void openSession(session.session_id)}>{title.length > 34 ? `${title.slice(0, 34)}…` : title}</button><button type="button" aria-label={`Rename ${title}`} title="Rename" onClick={() => void renameSession(session)}><Pencil size={13} /></button><button type="button" aria-label={`Delete ${title}`} title="Delete" onClick={() => void removeSession(session)}><Trash2 size={13} /></button></div></div>;
      })}</nav>}

      <div className="chat-footer">
        <span>
          {diagnostics
            ? `Planner: ${diagnostics.chat_planner === 'gemini' ? diagnostics.gemini_model : 'rule-based'} · Web search: ${diagnostics.web_search_provider}`
            : loading ? 'Waking the assistant…' : 'Assistant is not answering right now. Reload to try again.'}
        </span>
        <button type="button" className="text-button" onClick={startNewConversation} disabled={sending}>
          New conversation
        </button>
      </div>

      {error && (
        <div className="workspace-error chat-banner" role="alert">
          <CircleAlert size={16} /> <span>{error}</span>
        </div>
      )}
    </section>
  );
}
