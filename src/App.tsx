import { useEffect, useState, type FormEvent } from 'react';
import {
  ArrowUpRight,
  Bot,
  Check,
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  Clock3,
  Headphones,
  KeyRound,
  Languages,
  Mail,
  Menu,
  MessageCircle,
  Mic2,
  MoveUpRight,
  LockKeyhole,
  WalletCards,
  X,
} from 'lucide-react';
import { supabase } from '@/lib/supabase';

type AuthMode = 'login' | 'signup';
type Feedback = { type: 'error' | 'success'; message: string } | null;

type AuthPanelProps = {
  mode: AuthMode;
  onModeChange: (mode: AuthMode) => void;
  onClose: () => void;
};

const incidents = [
  { initials: 'AS', name: 'Ananya Sharma', detail: 'Paid ₹2,499 · Order #KP-2841', time: '2m', status: 'Resolved', tone: 'green' },
  { initials: 'RM', name: 'Rahul Mehta', detail: 'Money debited · Order #KP-2837', time: '8m', status: 'Escalated', tone: 'orange' },
  { initials: 'NP', name: 'Neha Patel', detail: 'Voice note · Payment pending', time: '14m', status: 'Investigating', tone: 'blue' },
];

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
      setFeedback({ type: 'error', message: result.error.message });
    } else {
      setFeedback({
        type: 'success',
        message: mode === 'login' ? 'Welcome back. Your workspace is ready.' : 'Your Jarvis workspace is ready to explore.',
      });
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
        <h2 id="auth-title">{mode === 'login' ? 'Welcome back.' : 'Start resolving faster.'}</h2>
        <p className="auth-intro">{mode === 'login' ? 'Sign in to see every customer case, clearly.' : 'Give your support team an AI co-pilot for WhatsApp.'}</p>
        <form onSubmit={handleSubmit} className="auth-form">
          <label htmlFor="email">Work email</label>
          <div className="input-wrap"><Mail size={17} /><input id="email" type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="you@yourbrand.com" required /></div>
          <label htmlFor="password">Password</label>
          <div className="input-wrap"><KeyRound size={17} /><input id="password" type="password" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} value={password} onChange={(event) => setPassword(event.target.value)} placeholder="At least 6 characters" minLength={6} required /></div>
          {feedback && <p className={'auth-feedback ' + feedback.type}>{feedback.message}</p>}
          <button className="primary-button auth-submit" type="submit" disabled={isSubmitting}>
            {isSubmitting ? 'Opening your workspace...' : mode === 'login' ? 'Sign in to Jarvis' : 'Create workspace'}
            {!isSubmitting && <ArrowUpRight size={17} />}
          </button>
        </form>
        <p className="auth-switch">{mode === 'login' ? 'New to Jarvis?' : 'Already have a workspace?'} <button onClick={() => { setFeedback(null); onModeChange(mode === 'login' ? 'signup' : 'login'); }}>{mode === 'login' ? 'Create an account' : 'Sign in'}</button></p>
        <div className="secure-note"><LockKeyhole size={14} /> Your workspace is private and secure.</div>
      </section>
    </div>
  );
}

function Workspace({ onSignOut }: { onSignOut: () => void }) {
  return (
    <main className="workspace-shell">
      <header className="workspace-topbar">
        <div className="brand brand-dark"><span className="brand-symbol"><Bot size={18} /></span><span>jarvis<span className="brand-dot">.</span></span></div>
        <div className="workspace-actions"><span className="live-dot" /><span className="live-label">Agent is live</span><button className="avatar" onClick={onSignOut}>JS</button></div>
      </header>
      <div className="workspace-content">
        <div className="workspace-heading"><div><p className="eyebrow light-eyebrow">TUESDAY, 15 DECEMBER 2026</p><h1>Good morning, Jai.</h1><p>Here’s what Jarvis handled while you were away.</p></div><button className="outline-light-button"><MessageCircle size={17} /> Open WhatsApp inbox <ArrowUpRight size={16} /></button></div>
        <div className="metric-grid">
          <article className="metric-card"><div className="metric-icon metric-blue"><MessageCircle size={18} /></div><span>Messages handled</span><strong>1,284</strong><small><span className="positive">+18.4%</span> from last week</small></article>
          <article className="metric-card"><div className="metric-icon metric-green"><CheckCircle2 size={18} /></div><span>Resolved by Jarvis</span><strong>91.8%</strong><small><span className="positive">+4.2%</span> resolution rate</small></article>
          <article className="metric-card"><div className="metric-icon metric-orange"><Clock3 size={18} /></div><span>Average first reply</span><strong>42 sec</strong><small><span className="positive">-12 sec</span> faster than before</small></article>
        </div>
        <div className="workspace-grid">
          <section className="inbox-card"><div className="card-heading"><div><p className="eyebrow light-eyebrow">LIVE INBOX</p><h2>Recent conversations</h2></div><button className="text-button">View all <ChevronRight size={15} /></button></div><div className="incident-list">{incidents.map((incident) => <div className="incident-row" key={incident.name}><div className={'customer-avatar ' + incident.tone}>{incident.initials}</div><div className="incident-copy"><strong>{incident.name}</strong><span>{incident.detail}</span></div><div className={'status-pill ' + incident.tone}>{incident.status}</div><span className="incident-time">{incident.time}</span><ChevronRight size={16} className="row-chevron" /></div>)}</div></section>
          <section className="case-card"><div className="case-top"><div className="case-icon"><CircleAlert size={20} /></div><div><p className="eyebrow light-eyebrow">NEEDS YOUR EYES</p><h2>3 cases escalated</h2></div></div><p>Jarvis has prepared the full context for each one. No more asking customers to repeat themselves.</p><button className="secondary-dark-button">Review case files <ArrowUpRight size={16} /></button></section>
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
    return () => {
      mounted = false;
      authListener.subscription.unsubscribe();
    };
  }, []);

  const openAuth = (mode: AuthMode) => {
    setAuthMode(mode);
    setAuthOpen(true);
    setIsMenuOpen(false);
  };

  const handleSignOut = async () => {
    await supabase.auth.signOut();
    setHasSession(false);
  };

  if (sessionReady && hasSession) return <Workspace onSignOut={handleSignOut} />;

  return (
    <div className="site-shell">
      <header className="site-header">
        <a href="#top" className="brand"><span className="brand-symbol"><Bot size={18} /></span><span>jarvis<span className="brand-dot">.</span></span></a>
        <nav className={'main-nav ' + (isMenuOpen ? 'menu-open' : '')}><a href="#how-it-works" onClick={() => setIsMenuOpen(false)}>How it works</a><a href="#why-jarvis" onClick={() => setIsMenuOpen(false)}>Why Jarvis</a><a href="#for-brands" onClick={() => setIsMenuOpen(false)}>For brands</a><button className="mobile-login" onClick={() => openAuth('login')}>Sign in</button></nav>
        <div className="header-actions"><button className="sign-in-button" onClick={() => openAuth('login')}>Sign in</button><button className="header-cta" onClick={() => openAuth('signup')}>Get started <ArrowUpRight size={15} /></button></div>
        <button className="menu-toggle" aria-label="Toggle menu" onClick={() => setIsMenuOpen((open) => !open)}>{isMenuOpen ? <X size={22} /> : <Menu size={22} />}</button>
      </header>
      <main id="top">
        <section className="hero-section">
          <div className="hero-copy"><div className="hero-kicker"><span className="kicker-pulse" /> BUILT FOR THE MESSY MOMENTS</div><h1>The payment failed.<br /><em>Jarvis knows why.</em></h1><p className="hero-subtitle">An AI support agent for Indian commerce brands. It resolves payment complaints on WhatsApp—in Hindi, English, text, or voice.</p><div className="hero-buttons"><button className="primary-button" onClick={() => openAuth('signup')}>Meet your new support team <ArrowUpRight size={17} /></button><a className="watch-link" href="#how-it-works"><span className="play-icon"><ChevronRight size={14} fill="currentColor" /></span> See how it works</a></div><div className="hero-proof"><div className="proof-avatars"><span>AS</span><span>RM</span><span>NP</span><span>+2k</span></div><p><strong>2,000+ conversations</strong><br />resolved this month</p></div></div>
          <div className="hero-visual"><div className="gradient-orb orb-one" /><div className="gradient-orb orb-two" /><div className="dashboard-card"><div className="dashboard-top"><div className="mini-brand"><span className="mini-symbol"><Bot size={14} /></span>jarvis<span className="brand-dot">.</span></div><span className="dashboard-status"><i /> Live</span></div><div className="dashboard-title"><div><p className="eyebrow">TODAY’S OVERVIEW</p><h3>Support, handled.</h3></div><button className="tiny-button"><MoveUpRight size={14} /></button></div><div className="dashboard-stats"><div><strong>94<span>%</span></strong><small>resolved automatically</small></div><div className="stat-divider" /><div><strong>38<span>s</span></strong><small>average response</small></div></div><div className="progress-track"><span /></div><div className="chat-preview"><div className="chat-header"><div className="chat-avatar"><MessageCircle size={15} /></div><div><strong>WhatsApp inbox</strong><span>3 active conversations</span></div><span className="inbox-dot" /></div><div className="chat-message customer"><span className="chat-initials">RS</span><p>Paise kat gaye but order nahi aaya...</p><time>10:42</time></div><div className="chat-message jarvis"><span className="chat-initials"><Bot size={13} /></span><p>I’m checking this against your order now. One moment.</p><time>10:42</time></div><div className="checking-row"><span><span className="checking-dot" /> Checking payment status</span><Check size={14} /></div></div></div><div className="floating-badge badge-resolution"><span className="badge-icon"><CheckCircle2 size={17} /></span><span><strong>Resolved</strong><small>₹2,499 payment</small></span></div><div className="floating-badge badge-language"><span className="badge-icon blue-icon"><Languages size={17} /></span><span><strong>Hindi + English</strong><small>Understands both</small></span></div></div>
        </section>
        <section className="logo-strip"><p>BUILT FOR BRANDS THAT CARE ABOUT THE LAST MESSAGE</p><div className="logo-row"><span>the souled store</span><span>boAt</span><span>mamaearth</span><span>BEARDO</span><span>minimalist</span></div></section>
        <section className="story-section" id="why-jarvis"><div className="section-label"><span>01</span><span className="label-line" /><span>THE PROBLEM</span></div><div className="story-layout"><div><h2>The customer who paid twice is the customer you lose forever.</h2><p className="large-copy">When payment fails but money leaves the account, your customer doesn’t care whose system broke. They just want someone to tell them the truth.</p><a className="inline-link" href="#how-it-works">See what changes with Jarvis <ArrowUpRight size={16} /></a></div><div className="quote-card"><div className="quote-mark">“</div><p>My payment was deducted but the order still says failed. Please help.</p><div className="quote-footer"><span className="quote-avatar">RK</span><span><strong>Rahul, Bengaluru</strong><small>WhatsApp · 11:38 AM</small></span><MessageCircle size={20} /></div></div></div></section>
        <section className="process-section" id="how-it-works"><div className="section-label"><span>02</span><span className="label-line" /><span>HOW JARVIS THINKS</span></div><div className="process-heading"><h2>From “I’m checking”<br /><em>to actually checking.</em></h2><p>Jarvis doesn’t guess. It follows the trail, keeps the customer updated, and leaves your team a complete case file if a human needs to step in.</p></div><div className="feature-grid"><article className="feature-card feature-card-orange"><div className="feature-number">01</div><div className="feature-icon"><WalletCards size={22} /></div><h3>Checks the real story</h3><p>Matches payment status against the order, gateway, and bank reference. No assumptions. No copy-paste replies.</p><a href="#for-brands">Explore payment checks <ArrowUpRight size={15} /></a></article><article className="feature-card feature-card-blue"><div className="feature-number">02</div><div className="feature-icon"><Mic2 size={22} /></div><h3>Speaks their language</h3><p>Reads Hindi, English, Hinglish, and voice notes naturally—so customers never have to translate their problem.</p><a href="#for-brands">See the conversation <ArrowUpRight size={15} /></a></article><article className="feature-card feature-card-dark"><div className="feature-number">03</div><div className="feature-icon"><Headphones size={22} /></div><h3>Escalates with context</h3><p>When a human is needed, Jarvis hands over what happened, what it checked, and exactly what to do next.</p><a href="#for-brands">View a case file <ArrowUpRight size={15} /></a></article></div></section>
        <section className="audience-section" id="for-brands"><div className="audience-card"><div className="audience-copy"><div className="section-label light-label"><span>03</span><span className="label-line" /><span>FOR THE BRANDS IN BETWEEN</span></div><h2>Big enough to care.<br /><em>Small enough to move fast.</em></h2><p>Jarvis is for the D2C team where one or two people still answer WhatsApp on a phone—and every unresolved complaint hits personally.</p><button className="light-button" onClick={() => openAuth('signup')}>Bring Jarvis to your brand <ArrowUpRight size={17} /></button></div><div className="audience-stat"><span>01—02</span><strong>people</strong><p>answering support<br />for most of our customers</p><div className="stat-rule" /><span>100%</span><strong>context</strong><p>in every handover,<br />every single time</p></div></div></section>
      </main>
      <footer className="site-footer"><a href="#top" className="brand"><span className="brand-symbol"><Bot size={18} /></span><span>jarvis<span className="brand-dot">.</span></span></a><p>Support that sees the whole story.</p><div><a href="#why-jarvis">Why Jarvis</a><a href="#how-it-works">How it works</a><a href="#top">Privacy</a></div></footer>
      <button className="whatsapp-float" onClick={() => openAuth('signup')}><MessageCircle size={19} /><span>Chat with Jarvis</span></button>
      {authOpen && <AuthPanel mode={authMode} onModeChange={setAuthMode} onClose={() => setAuthOpen(false)} />}
    </div>
  );
}

export default App;
