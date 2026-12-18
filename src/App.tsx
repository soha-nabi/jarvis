import { useEffect, useMemo, useState, type FormEvent } from 'react';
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
  KeyRound,
  Languages,
  Lightbulb,
  ListChecks,
  LockKeyhole,
  Mail,
  Menu,
  MessageCircle,
  Mic2,
  MoveUpRight,
  Plug,
  Repeat2,
  Settings2,
  Sparkles,
  Target,
  X,
} from 'lucide-react';
import { isSupabaseConfigured, supabase } from '@/lib/supabase';

type AuthMode = 'login' | 'signup';
type Feedback = { type: 'error' | 'success'; message: string } | null;
type CommitmentStatus = 'planned' | 'in_progress' | 'completed' | 'snoozed';
type Commitment = { id: string; title: string; details: string | null; status: CommitmentStatus; priority: 'low' | 'normal' | 'high'; due_at: string | null; source: string; };
type Goal = { id: string; title: string; details: string | null; progress: number; status: 'active' | 'paused' | 'completed'; };
type Activity = { id: string; category: string; title: string; details: string | null; created_at: string; };

type AuthPanelProps = {
  mode: AuthMode;
  onModeChange: (mode: AuthMode) => void;
  onClose: () => void;
};

const navItems = [
  { label: 'Personal Command Center', icon: Sparkles, active: true },
  { label: 'Commitments', icon: ListChecks },
  { label: 'Smart Calendar', icon: CalendarDays },
  { label: 'Goals and Habits', icon: Target },
  { label: 'Opportunity Intelligence', icon: Lightbulb },
  { label: 'Second Brain', icon: Brain },
  { label: 'Conversations', icon: MessageCircle },
  { label: 'Autonomous Follow-ups', icon: Repeat2 },
  { label: 'Attention and Approvals', icon: BellRing },
  { label: 'Growth Analytics', icon: BarChart3 },
  { label: 'Activity Timeline', icon: Clock3 },
  { label: 'Integrations', icon: Plug },
  { label: 'Settings', icon: Settings2 },
];

const featureCards = [
  { number: '01', icon: Brain, title: 'Remembers what matters.', description: "Promises, deadlines, goals and everything you don't want to forget. Jarvis builds a personal memory that stays with you.", cta: 'Explore memory', tone: 'orange' },
  { number: '02', icon: CalendarDays, title: 'Turns chaos into clarity.', description: 'Send a voice note, screenshot or brain dump. Jarvis transforms your thoughts into structured commitments and an actionable schedule.', cta: 'See how it plans', tone: 'blue' },
  { number: '03', icon: Repeat2, title: 'Follows through intelligently.', description: 'When a task is missed or plans change, Jarvis finds available time, proposes a new schedule and follows up until the commitment is addressed.', cta: 'Explore automation', tone: 'dark' },
];

const formatDueDate = (value: string | null): string => {
  if (!value) return 'No deadline';
  return new Intl.DateTimeFormat('en-IN', { weekday: 'short', month: 'short', day: 'numeric' }).format(new Date(value));
};

const formatActivityDate = (value: string): string => new Intl.DateTimeFormat('en-IN', { month: 'short', day: 'numeric' }).format(new Date(value));

function AuthPanel({ mode, onModeChange, onClose }: AuthPanelProps) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [feedback, setFeedback] = useState<Feedback>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFeedback(null);
    setIsSubmitting(true);

    const result = mode === 'login'
      ? await supabase.auth.signInWithPassword({ email, password })
      : await supabase.auth.signUp({ email, password });

    if (result.error) {
      console.error('Authentication request failed', result.error);
      setFeedback({ type: 'error', message: isSupabaseConfigured ? 'We couldn’t open your workspace. Check your details and try again.' : 'Authentication is not connected in this preview yet.' });
    } else {
      setFeedback({ type: 'success', message: mode === 'login' ? 'Welcome back. Your personal command center is ready.' : 'Your Jarvis workspace is ready to explore.' });
    }

    setIsSubmitting(false);
  };

  return (
    <div className="auth-overlay" role="dialog" aria-modal="true" aria-labelledby="auth-title">
      <button className="overlay-dismiss" aria-label="Close sign in" onClick={onClose} />
      <section className="auth-panel">
        <button className="icon-button panel-close" aria-label="Close sign in" onClick={onClose}><X size={18} /></button>
        <div className="auth-mark"><Bot size={20} strokeWidth={2.3} /></div>
        <p className="eyebrow">JARVIS WORKSPACE</p>
        <h2 id="auth-title">{mode === 'login' ? 'Welcome back.' : 'Start keeping up.'}</h2>
        <p className="auth-intro">{mode === 'login' ? 'Sign in to see what matters today.' : 'Give everything on your mind a place, a plan and a next step.'}</p>
        <form onSubmit={handleSubmit} className="auth-form">
          <label htmlFor="email">Email</label>
          <div className="input-wrap"><Mail size={17} /><input id="email" type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="you@example.com" required /></div>
          <label htmlFor="password">Password</label>
          <div className="input-wrap"><KeyRound size={17} /><input id="password" type="password" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} value={password} onChange={(event) => setPassword(event.target.value)} placeholder="At least 6 characters" minLength={6} required /></div>
          {feedback && <p className={'auth-feedback ' + feedback.type}>{feedback.message}</p>}
          <button className="primary-button auth-submit" type="submit" disabled={isSubmitting}>
            {isSubmitting ? 'Opening your workspace...' : mode === 'login' ? 'Sign in to Jarvis' : 'Create workspace'}
            {!isSubmitting && <ArrowUpRight size={17} />}
          </button>
        </form>
        <p className="auth-switch">{mode === 'login' ? 'New to Jarvis?' : 'Already have a workspace?'} <button onClick={() => { setFeedback(null); onModeChange(mode === 'login' ? 'signup' : 'login'); }}>{mode === 'login' ? 'Create an account' : 'Sign in'}</button></p>
        <div className="secure-note"><LockKeyhole size={14} /> Your personal context stays private.</div>
      </section>
    </div>
  );
}

function Workspace({ onSignOut }: { onSignOut: () => void }) {
  const [commitments, setCommitments] = useState<Commitment[]>([]);
  const [goals, setGoals] = useState<Goal[]>([]);
  const [activities, setActivities] = useState<Activity[]>([]);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);

  useEffect(() => {
    let mounted = true;
    const loadWorkspace = async () => {
      const [commitmentResult, goalResult, activityResult] = await Promise.all([
        supabase.from('personal_commitments').select('id, title, details, status, priority, due_at, source').order('due_at', { ascending: true, nullsFirst: false }),
        supabase.from('personal_goals').select('id, title, details, progress, status').order('created_at', { ascending: false }),
        supabase.from('personal_activity').select('id, category, title, details, created_at').order('created_at', { ascending: false }).limit(5),
      ]);

      if (!mounted) return;
      const firstError = commitmentResult.error ?? goalResult.error ?? activityResult.error;
      if (firstError) {
        console.error('Workspace data request failed', firstError);
        setWorkspaceError('Your workspace data could not be loaded yet.');
        return;
      }

      setCommitments((commitmentResult.data ?? []) as Commitment[]);
      setGoals((goalResult.data ?? []) as Goal[]);
      setActivities((activityResult.data ?? []) as Activity[]);
    };

    loadWorkspace();
    return () => { mounted = false; };
  }, []);

  const upcomingCommitments = useMemo(() => commitments.filter((commitment) => commitment.status !== 'completed').slice(0, 4), [commitments]);
  const activeCommitments = commitments.filter((commitment) => commitment.status !== 'completed').length;
  const completedCommitments = commitments.filter((commitment) => commitment.status === 'completed').length;
  const completionProgress = commitments.length ? Math.round((completedCommitments / commitments.length) * 100) : 0;
  const averageGoalProgress = goals.length ? Math.round(goals.reduce((total, goal) => total + goal.progress, 0) / goals.length) : 0;
  const todayLabel = new Intl.DateTimeFormat('en-IN', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }).format(new Date()).toUpperCase();

  return (
    <main className="workspace-shell">
      <header className="workspace-topbar">
        <div className="brand brand-dark"><span className="brand-symbol"><Bot size={18} /></span><span>jarvis<span className="brand-dot">.</span></span></div>
        <div className="workspace-actions"><span className="live-dot" /><span className="live-label">Your context is ready</span><button className="avatar" onClick={onSignOut}>JS</button></div>
      </header>
      <div className="workspace-layout">
        <aside className="workspace-sidebar">
          <p className="workspace-sidebar-label">YOUR JARVIS</p>
          <nav className="workspace-nav">{navItems.map((item) => { const Icon = item.icon; return <a className={'workspace-nav-item' + (item.active ? ' active' : '')} href={item.active ? '#command-center' : '#command-center'} key={item.label}><Icon size={15} /><span>{item.label}</span></a>; })}</nav>
        </aside>
        <div className="workspace-content workspace-main" id="command-center">
          <div className="workspace-heading"><div><p className="eyebrow light-eyebrow">{todayLabel}</p><h1>Good morning, Jai.</h1><p>Your day, with a little more room to think.</p></div><button className="outline-light-button"><MessageCircle size={17} /> Talk to Jarvis <ArrowUpRight size={16} /></button></div>
          {workspaceError && <div className="workspace-error"><CircleAlert size={16} /> {workspaceError}</div>}
          <div className="metric-grid">
            <article className="metric-card"><div className="metric-icon metric-blue"><ListChecks size={18} /></div><span>Active commitments</span><strong>{activeCommitments}</strong><small>{commitments.length ? 'kept in view for today' : 'Add your first commitment'}</small></article>
            <article className="metric-card"><div className="metric-icon metric-green"><CheckCircle2 size={18} /></div><span>Weekly completion</span><strong>{completionProgress}%</strong><small>{completedCommitments} completed from {commitments.length} total</small></article>
            <article className="metric-card"><div className="metric-icon metric-orange"><Target size={18} /></div><span>Goal momentum</span><strong>{averageGoalProgress}%</strong><small>{goals.length ? goals.length + ' active goals' : 'Set a goal to build momentum'}</small></article>
          </div>
          <div className="workspace-grid">
            <section className="inbox-card" id="commitments"><div className="card-heading"><div><p className="eyebrow light-eyebrow">UP NEXT</p><h2>Active commitments</h2></div><button className="text-button">View all <ChevronRight size={15} /></button></div><div className="commitment-list">{upcomingCommitments.length ? upcomingCommitments.map((commitment) => <div className="commitment-row" key={commitment.id}><div className={'commitment-check ' + commitment.priority}><Check size={14} /></div><div className="commitment-copy"><strong>{commitment.title}</strong><span>{commitment.details ?? 'Jarvis is keeping this in view.'}</span></div><div className="commitment-due">{formatDueDate(commitment.due_at)}</div></div>) : <div className="empty-state"><Sparkles size={18} /><strong>Your command center is clear.</strong><span>Send Jarvis a task, voice note or screenshot to start.</span></div>}</div></section>
            <section className="case-card weekly-card" id="goals"><div className="case-top"><div className="case-icon"><CalendarDays size={20} /></div><div><p className="eyebrow light-eyebrow">WEEKLY RHYTHM</p><h2>Make room for what matters</h2></div></div><div className="weekly-progress"><div><span>Completion progress</span><strong>{completionProgress}%</strong></div><div className="progress-track"><span style={{ width: completionProgress + '%' }} /></div></div><p>{goals.length ? 'Jarvis is balancing your commitments around your goals.' : 'Your next goal will give Jarvis a better sense of what to protect.'}</p><button className="secondary-dark-button">Plan my week <ArrowUpRight size={16} /></button></section>
          </div>
          <div className="workspace-lower-grid" id="activity">
            <section className="inbox-card"><div className="card-heading"><div><p className="eyebrow light-eyebrow">RECENTLY</p><h2>Activity timeline</h2></div><Clock3 size={17} className="muted-icon" /></div><div className="activity-list">{activities.length ? activities.map((activity) => <div className="activity-row" key={activity.id}><div className="activity-dot" /><div><strong>{activity.title}</strong><span>{activity.details ?? activity.category} · {formatActivityDate(activity.created_at)}</span></div></div>) : <div className="empty-state compact"><Clock3 size={18} /><span>Your planning history will appear here.</span></div>}</div></section>
            <section className="inbox-card"><div className="card-heading"><div><p className="eyebrow light-eyebrow">SECOND BRAIN</p><h2>Keep the thread</h2></div><BookOpen size={17} className="muted-icon" /></div><div className="brain-prompt"><Brain size={18} /><p>Drop in an idea, promise or screenshot. Jarvis will give it a place and a next step.</p></div><button className="secondary-dark-button">Open memory <ArrowUpRight size={16} /></button></section>
          </div>
        </div>
      </div>
    </main>
  );
}

function App() {
  const [authOpen, setAuthOpen] = useState(false);
  const [authMode, setAuthMode] = useState<AuthMode>('login');
  const [isMenuOpen, setIsMenuOpen] = useState(false);
  const [sessionReady, setSessionReady] = useState(false);
  const [hasSession, setHasSession] = useState(false);
  const kippsWhatsAppUrl = import.meta.env.VITE_KIPPS_WHATSAPP_URL ?? '';

  useEffect(() => {
    let mounted = true;
    supabase.auth.getSession().then(({ data }) => {
      if (mounted) {
        setHasSession(Boolean(data.session));
        setSessionReady(true);
      }
    });
    const { data: authListener } = supabase.auth.onAuthStateChange((_event, session) => {
      if (mounted) {
        setHasSession(Boolean(session));
        if (session) setAuthOpen(false);
      }
    });
    return () => { mounted = false; authListener.subscription.unsubscribe(); };
  }, []);

  const openAuth = (mode: AuthMode) => { setAuthMode(mode); setAuthOpen(true); setIsMenuOpen(false); };
  const handleSignOut = async () => { await supabase.auth.signOut(); setHasSession(false); };
  if (sessionReady && hasSession) return <Workspace onSignOut={handleSignOut} />;

  return (
    <div className="site-shell">
      <header className="site-header">
        <a href="#top" className="brand"><span className="brand-symbol"><Bot size={18} /></span><span>jarvis<span className="brand-dot">.</span></span></a>
        <nav className={'main-nav ' + (isMenuOpen ? 'menu-open' : '')}><a href="#how-it-works" onClick={() => setIsMenuOpen(false)}>How it works</a><a href="#why-jarvis" onClick={() => setIsMenuOpen(false)}>Why Jarvis</a><a href="#for-you" onClick={() => setIsMenuOpen(false)}>For you</a><button className="mobile-login" onClick={() => openAuth('login')}>Sign in</button></nav>
        <div className="header-actions"><button className="sign-in-button" onClick={() => openAuth('login')}>Sign in</button><button className="header-cta" onClick={() => openAuth('signup')}>Get started <ArrowUpRight size={15} /></button></div>
        <button className="menu-toggle" aria-label="Toggle menu" onClick={() => setIsMenuOpen((open) => !open)}>{isMenuOpen ? <X size={22} /> : <Menu size={22} />}</button>
      </header>
      <main id="top">
        <section className="hero-section">
          <div className="hero-copy"><div className="hero-kicker"><span className="kicker-pulse" /> BUILT FOR THE MESSY MOMENTS</div><h1>Life gets busy.<br /><em>Jarvis keeps up.</em></h1><p className="hero-subtitle">Your personal AI chief of staff on WhatsApp. Jarvis remembers what matters, organizes your commitments and helps you get things done — in your language, on your terms.</p><div className="hero-buttons"><button className="primary-button" onClick={() => openAuth('signup')}>Meet your Jarvis <ArrowUpRight size={17} /></button><a className="watch-link" href="#how-it-works"><span className="play-icon"><ChevronRight size={14} fill="currentColor" /></span> See how it works</a></div><div className="hero-proof"><span className="proof-mark"><CheckCircle2 size={16} /></span><p><strong>Text, voice and screenshots.</strong><br />One intelligent assistant.</p></div></div>
          <div className="hero-visual"><div className="gradient-orb orb-one" /><div className="gradient-orb orb-two" /><div className="dashboard-card"><div className="dashboard-top"><div className="mini-brand"><span className="mini-symbol"><Bot size={14} /></span>jarvis<span className="brand-dot">.</span></div><span className="dashboard-status"><i /> Product preview</span></div><div className="dashboard-title"><div><p className="eyebrow">YOUR DAY, AT A GLANCE</p><h3>Life, handled.</h3></div><button className="tiny-button"><MoveUpRight size={14} /></button></div><div className="dashboard-stats"><div><strong>4</strong><small>active commitments</small></div><div className="stat-divider" /><div><strong>72<span>%</span></strong><small>weekly completion</small></div></div><div className="progress-track"><span style={{ width: '72%' }} /></div><div className="chat-preview"><div className="chat-header"><div className="chat-avatar"><MessageCircle size={15} /></div><div><strong>Jarvis on WhatsApp</strong><span>Planning with you</span></div><span className="inbox-dot" /></div><div className="chat-message customer"><span className="chat-initials">JS</span><p>I have too much to do tomorrow.</p><time>10:42</time></div><div className="chat-message jarvis"><span className="chat-initials"><Bot size={13} /></span><p>I’ve organized your priorities and found time for everything important.</p><time>10:42</time></div><div className="checking-row"><span><span className="checking-dot" /> Execution plan prepared</span><Check size={14} /></div></div></div><div className="floating-badge badge-resolution"><span className="badge-icon"><CheckCircle2 size={17} /></span><span><strong>Commitment scheduled</strong><small>Sunday deadline</small></span></div><div className="floating-badge badge-language"><span className="badge-icon blue-icon"><Languages size={17} /></span><span><strong>Hindi + English</strong><small>Understands both</small></span></div></div>
        </section>
        <section className="logo-strip"><p>BUILT FOR PEOPLE WITH MORE AMBITION THAN TIME</p><div className="logo-row"><span>Students</span><span>Founders</span><span>Creators</span><span>Freelancers</span><span>Professionals</span></div></section>
        <section className="story-section" id="why-jarvis"><div className="section-label"><span>01</span><span className="label-line" /><span>THE PROBLEM</span></div><div className="story-layout"><div><h2>Your brain was never meant to be a to-do list.</h2><p className="large-copy">Deadlines, appointments, unfinished tasks, promises and ideas. Life moves faster than your ability to keep track of it. Jarvis gives everything on your mind a place, a plan and a next step.</p><a className="inline-link" href="#how-it-works">See what changes with Jarvis <ArrowUpRight size={16} /></a></div><div className="quote-card"><div className="quote-mark">“</div><p>I have an interview on Monday, a deadline on Sunday and three things I promised to finish tonight. Where do I even start?</p><div className="quote-footer"><span className="quote-avatar">JS</span><span><strong>Example WhatsApp message</strong><small>One moment, made actionable</small></span><MessageCircle size={20} /></div></div></div></section>
        <section className="process-section" id="how-it-works"><div className="section-label"><span>02</span><span className="label-line" /><span>HOW JARVIS THINKS</span></div><div className="process-heading"><h2>From “I’ll do it later”<br /><em>to actually getting it done.</em></h2><p>Jarvis doesn’t just remind you. It understands your commitments, makes a plan and follows through when life gets in the way.</p></div><div className="feature-grid">{featureCards.map((card) => { const Icon = card.icon; return <article className={'feature-card feature-card-' + card.tone} key={card.number}><div className="feature-number">{card.number}</div><div className="feature-icon"><Icon size={22} /></div><h3>{card.title}</h3><p>{card.description}</p><a href="#for-you">{card.cta} <ArrowUpRight size={15} /></a></article>; })}</div></section>
        <section className="audience-section" id="for-you"><div className="audience-card"><div className="audience-copy"><div className="section-label light-label"><span>03</span><span className="label-line" /><span>FOR THE ALWAYS-ON GENERATION</span></div><h2>Big ambitions.<br /><em>Less mental clutter.</em></h2><p>For the student balancing deadlines, the founder building something meaningful and the professional juggling a hundred responsibilities. Jarvis takes care of the details so you can focus on what matters.</p><button className="light-button" onClick={() => openAuth('signup')}>Make Jarvis yours <ArrowUpRight size={17} /></button></div><div className="audience-stat"><span>01</span><strong>One conversation.</strong><p>Your tasks, appointments, goals and commitments in one place.</p><div className="stat-rule" /><span>24/7</span><strong>Persistent memory.</strong><p>Your saved context stays available whenever you return.</p></div></div></section>
      </main>
      <footer className="site-footer"><a href="#top" className="brand"><span className="brand-symbol"><Bot size={18} /></span><span>jarvis<span className="brand-dot">.</span></span></a><p>Intelligence that follows through.</p><div><a href="#why-jarvis">Why Jarvis</a><a href="#how-it-works">How it works</a><a href="#for-you">For you</a></div></footer>
      {kippsWhatsAppUrl ? <a className="whatsapp-float" href={kippsWhatsAppUrl} target="_blank" rel="noreferrer"><MessageCircle size={19} /><span>Chat with Jarvis</span></a> : <button className="whatsapp-float" onClick={() => openAuth('signup')}><MessageCircle size={19} /><span>Chat with Jarvis</span></button>}
      {authOpen && <AuthPanel mode={authMode} onModeChange={setAuthMode} onClose={() => setAuthOpen(false)} />}
    </div>
  );
}

export default App;
