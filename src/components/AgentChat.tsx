import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { Bot, CircleAlert, RefreshCw, Send, Sparkles, User as UserIcon } from 'lucide-react';
import {
  fetchDiagnostics,
  loadAgentSession,
  sendAgentMessage,
  type AgentChatMessage,
  type AgentDiagnostics,
} from '@/lib/jarvisEngine';

type ChatTurn = {
  role: 'user' | 'assistant';
  content: string;
  timestamp: string;
  status?: string;
  tools?: string[];
  error?: boolean;
};

const timeLabel = (value: string): string => {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return '';
  return new Intl.DateTimeFormat('en-IN', { hour: 'numeric', minute: '2-digit' }).format(parsed);
};

const toTurns = (messages: AgentChatMessage[]): ChatTurn[] =>
  messages.map((message) => ({
    role: message.role,
    content: message.content,
    timestamp: message.timestamp,
  }));

/**
 * The dashboard chat. Every turn is a real POST to the FastAPI orchestrator and
 * the transcript is read back from the backend, so a refresh keeps it.
 */
export function AgentChat({ onActionComplete }: { onActionComplete: () => Promise<void> | void }) {
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [input, setInput] = useState('');
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [diagnostics, setDiagnostics] = useState<AgentDiagnostics | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const timezone = useMemo(
    () => Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Kolkata',
    []
  );

  const refreshHistory = useCallback(async () => {
    setLoading(true);
    const [history, diag] = await Promise.all([loadAgentSession(), fetchDiagnostics()]);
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
    if (scrollRef.current) {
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
      },
    ]);
    setSending(false);

    // Successful actions must show up in the dashboard immediately.
    await onActionComplete();
  };

  const startNewConversation = () => {
    setSessionId(null);
    setTurns([]);
    setError(null);
  };

  const blocking = diagnostics?.blocking_issues ?? [];
  const warnings = diagnostics?.warnings ?? [];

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

      <div className="chat-transcript" ref={scrollRef}>
        {turns.length === 0 && !loading && (
          <div className="chat-empty">
            <Sparkles size={18} />
            <strong>Nothing here yet.</strong>
            <span>
              Ask for a task, a memory, a web search or your agenda. Every answer comes from the
              backend and is saved.
            </span>
          </div>
        )}
        {turns.map((turn, index) => (
          <div className={'chat-turn chat-turn-' + turn.role + (turn.error ? ' chat-turn-error' : '')} key={`${turn.timestamp}-${index}`}>
            <span className="chat-avatar-sm">
              {turn.role === 'user' ? <UserIcon size={13} /> : <Bot size={13} />}
            </span>
            <div className="chat-bubble">
              <p>{turn.content}</p>
              <div className="chat-meta">
                <time>{timeLabel(turn.timestamp)}</time>
                {turn.status && <span className="chat-pill">{turn.status.replace('_', ' ')}</span>}
                {(turn.tools ?? []).map((tool) => (
                  <span className="chat-pill chat-pill-tool" key={tool}>
                    {tool}
                  </span>
                ))}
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
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="e.g., Remind me to submit the Kipps demo tonight, then find hackathons I can still enter"
          disabled={sending || loading}
          aria-label="Message JARVIS"
        />
        <button
          type="submit"
          className="secondary-dark-button compact-btn"
          disabled={sending || loading || !input.trim()}
        >
          <Send size={14} /> Send
        </button>
      </form>

      <div className="chat-footer">
        <span>
          {diagnostics
            ? `Planner: ${diagnostics.chat_planner === 'gemini' ? diagnostics.gemini_model : 'rule-based'} · Web search: ${diagnostics.web_search_provider}`
            : 'Backend diagnostics unavailable'}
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
