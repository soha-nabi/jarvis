import { useEffect, useState } from 'react';
import type { Session } from '@supabase/supabase-js';
import {
  ArrowUpRight,
  Bot,
  Brain,
  CalendarDays,
  Check,
  CheckCircle2,
  ChevronRight,
  Languages,
  Menu,
  MessageCircle,
  MoveUpRight,
  Repeat2,
  X,
} from 'lucide-react';
import { AuthPanel, type AuthMode } from '@/components/AuthPanel';
import { PersonalWorkspace } from '@/components/PersonalWorkspace';
import { WhatsAppToggle } from '@/components/WhatsAppToggle';
import { supabase } from '@/lib/supabase';

const featureCards = [
  {
    number: '01',
    icon: Brain,
    title: 'Remembers what matters.',
    description:
      "Promises, deadlines, goals and everything you don't want to forget. Jarvis builds a personal memory that stays with you.",
    cta: 'Explore memory',
    tone: 'orange',
  },
  {
    number: '02',
    icon: CalendarDays,
    title: 'Turns chaos into clarity.',
    description:
      'Send a voice note, screenshot or brain dump. Jarvis transforms your thoughts into structured commitments and an actionable schedule.',
    cta: 'See how it plans',
    tone: 'blue',
  },
  {
    number: '03',
    icon: Repeat2,
    title: 'Follows through intelligently.',
    description:
      'When a task is missed or plans change, Jarvis finds available time, proposes a new schedule and follows up until the commitment is addressed.',
    cta: 'Explore automation',
    tone: 'dark',
  },
];

function App() {
  const [authOpen, setAuthOpen] = useState(false);
  const [authMode, setAuthMode] = useState<AuthMode>('login');
  const [isMenuOpen, setIsMenuOpen] = useState(false);
  const [sessionReady, setSessionReady] = useState(false);
  const [session, setSession] = useState<Session | null>(null);

  useEffect(() => {
    let mounted = true;
    supabase.auth.getSession().then(({ data }) => {
      if (mounted) {
        setSession(data.session ?? null);
        setSessionReady(true);
      }
    });
    const { data: authListener } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      if (mounted) {
        setSession(nextSession ?? null);
        setSessionReady(true);
        if (nextSession) setAuthOpen(false);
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
    setSession(null);
  };

  if (sessionReady && session) {
    return <PersonalWorkspace user={session.user} onSignOut={handleSignOut} />;
  }

  return (
    <div className="site-shell">
      <header className="site-header">
        <a href="#top" className="brand">
          <span className="brand-symbol">
            <Bot size={18} />
          </span>
          <span>
            jarvis<span className="brand-dot">.</span>
          </span>
        </a>
        <nav className={'main-nav ' + (isMenuOpen ? 'menu-open' : '')}>
          <a href="#how-it-works" onClick={() => setIsMenuOpen(false)}>
            How it works
          </a>
          <a href="#why-jarvis" onClick={() => setIsMenuOpen(false)}>
            Why Jarvis
          </a>
          <a href="#for-you" onClick={() => setIsMenuOpen(false)}>
            For you
          </a>
          <button className="mobile-login" onClick={() => openAuth('login')}>
            Sign in
          </button>
        </nav>
        <div className="header-actions">
          <button className="sign-in-button" onClick={() => openAuth('login')}>
            Sign in
          </button>
          <button className="header-cta" onClick={() => openAuth('signup')}>
            Get started <ArrowUpRight size={15} />
          </button>
        </div>
        <button
          className="menu-toggle"
          aria-label="Toggle menu"
          onClick={() => setIsMenuOpen((open) => !open)}
        >
          {isMenuOpen ? <X size={22} /> : <Menu size={22} />}
        </button>
      </header>
      <main id="top">
        <section className="hero-section">
          <div className="hero-copy">
            <div className="hero-kicker">
              <span className="kicker-pulse" /> BUILT FOR THE MESSY MOMENTS
            </div>
            <h1>
              Life gets busy.
              <br />
              <em>Jarvis keeps up.</em>
            </h1>
            <p className="hero-subtitle">
              Your personal AI chief of staff on WhatsApp. Jarvis remembers what matters, organizes
              your commitments and helps you get things done — in your language, on your terms.
            </p>
            <div className="hero-buttons">
              <button className="primary-button" onClick={() => openAuth('signup')}>
                Meet your Jarvis <ArrowUpRight size={17} />
              </button>
              <a className="watch-link" href="#how-it-works">
                <span className="play-icon">
                  <ChevronRight size={14} fill="currentColor" />
                </span>{' '}
                See how it works
              </a>
            </div>
            <div className="hero-proof">
              <span className="proof-mark">
                <CheckCircle2 size={16} />
              </span>
              <p>
                <strong>Text, voice and screenshots.</strong>
                <br />
                One intelligent assistant.
              </p>
            </div>
          </div>
          <div className="hero-visual">
            <div className="gradient-orb orb-one" />
            <div className="gradient-orb orb-two" />
            <div className="dashboard-card">
              <div className="dashboard-top">
                <div className="mini-brand">
                  <span className="mini-symbol">
                    <Bot size={14} />
                  </span>
                  jarvis<span className="brand-dot">.</span>
                </div>
                <span className="dashboard-status">
                  <i /> Product preview
                </span>
              </div>
              <div className="dashboard-title">
                <div>
                  <p className="eyebrow">2 UPCOMING DEADLINES</p>
                  <h3>Life, handled.</h3>
                </div>
                <a className="tiny-button" href="#how-it-works" aria-label="See how Jarvis plans">
                  <MoveUpRight size={14} />
                </a>
              </div>
              <div className="dashboard-stats">
                <div>
                  <strong>4</strong>
                  <small>active commitments</small>
                </div>
                <div className="stat-divider" />
                <div>
                  <strong>
                    72<span>%</span>
                  </strong>
                  <small>weekly completion</small>
                </div>
              </div>
              <div className="progress-track">
                <span style={{ width: '72%' }} />
              </div>
              <div className="chat-preview">
                <div className="chat-header">
                  <div className="chat-avatar">
                    <MessageCircle size={15} />
                  </div>
                  <div>
                    <strong>Jarvis on WhatsApp</strong>
                    <span>Planning with you</span>
                  </div>
                  <span className="inbox-dot" />
                </div>
                <div className="chat-message customer">
                  <span className="chat-initials">JS</span>
                  <p>I have too much to do tomorrow.</p>
                  <time>10:42</time>
                </div>
                <div className="chat-message jarvis">
                  <span className="chat-initials">
                    <Bot size={13} />
                  </span>
                  <p>I’ve organized your priorities and found time for everything important.</p>
                  <time>10:42</time>
                </div>
                <div className="checking-row">
                  <span>
                    <span className="checking-dot" /> Execution plan prepared
                  </span>
                  <Check size={14} />
                </div>
              </div>
            </div>
            <div className="floating-badge badge-resolution">
              <span className="badge-icon">
                <CheckCircle2 size={17} />
              </span>
              <span>
                <strong>Commitment scheduled</strong>
                <small>Sunday deadline</small>
              </span>
            </div>
            <div className="floating-badge badge-language">
              <span className="badge-icon blue-icon">
                <Languages size={17} />
              </span>
              <span>
                <strong>Hindi + English</strong>
                <small>Understands both</small>
              </span>
            </div>
          </div>
        </section>
        <section className="logo-strip">
          <p>BUILT FOR PEOPLE WITH MORE AMBITION THAN TIME</p>
          <div className="logo-row">
            <span>Students</span>
            <span>Founders</span>
            <span>Creators</span>
            <span>Freelancers</span>
            <span>Professionals</span>
          </div>
        </section>
        <section className="story-section" id="why-jarvis">
          <div className="section-label">
            <span>01</span>
            <span className="label-line" />
            <span>THE PROBLEM</span>
          </div>
          <div className="story-layout">
            <div>
              <h2>Your brain was never meant to be a to-do list.</h2>
              <p className="large-copy">
                Deadlines, appointments, unfinished tasks, promises and ideas. Life moves faster
                than your ability to keep track of it. Jarvis gives everything on your mind a place,
                a plan and a next step.
              </p>
              <a className="inline-link" href="#how-it-works">
                See what changes with Jarvis <ArrowUpRight size={16} />
              </a>
            </div>
            <div className="quote-card">
              <div className="quote-mark">“</div>
              <p>
                I have an interview on Monday, a deadline on Sunday and three things I promised to
                finish tonight. Where do I even start?
              </p>
              <div className="quote-footer">
                <span className="quote-avatar">JS</span>
                <span>
                  <strong>Example WhatsApp message</strong>
                  <small>One moment, made actionable</small>
                </span>
                <MessageCircle size={20} />
              </div>
            </div>
          </div>
        </section>
        <section className="process-section" id="how-it-works">
          <div className="section-label">
            <span>02</span>
            <span className="label-line" />
            <span>HOW JARVIS THINKS</span>
          </div>
          <div className="process-heading">
            <h2>
              From “I’ll do it later”
              <br />
              <em>to actually getting it done.</em>
            </h2>
            <p>
              Jarvis doesn’t just remind you. It understands your commitments, makes a plan and
              follows through when life gets in the way.
            </p>
          </div>
          <div className="feature-grid">
            {featureCards.map((card) => {
              const Icon = card.icon;
              return (
                <article className={'feature-card feature-card-' + card.tone} key={card.number}>
                  <div className="feature-number">{card.number}</div>
                  <div className="feature-icon">
                    <Icon size={22} />
                  </div>
                  <h3>{card.title}</h3>
                  <p>{card.description}</p>
                  <a href="#for-you">
                    {card.cta} <ArrowUpRight size={15} />
                  </a>
                </article>
              );
            })}
          </div>
        </section>
        <section className="audience-section" id="for-you">
          <div className="audience-card">
            <div className="audience-copy">
              <div className="section-label light-label">
                <span>03</span>
                <span className="label-line" />
                <span>FOR THE ALWAYS-ON GENERATION</span>
              </div>
              <h2>
                Big ambitions.
                <br />
                <em>Less mental clutter.</em>
              </h2>
              <p>
                For the student balancing deadlines, the founder building something meaningful and
                the professional juggling a hundred responsibilities. Jarvis takes care of the
                details so you can focus on what matters.
              </p>
              <button className="light-button" onClick={() => openAuth('signup')}>
                Make Jarvis yours <ArrowUpRight size={17} />
              </button>
            </div>
            <div className="audience-stat">
              <span>01</span>
              <strong>One conversation.</strong>
              <p>Your tasks, appointments, goals and commitments in one place.</p>
              <div className="stat-rule" />
              <span>24/7</span>
              <strong>Persistent memory.</strong>
              <p>Your saved context stays available whenever you return.</p>
            </div>
          </div>
        </section>
      </main>
      <footer className="site-footer">
        <a href="#top" className="brand">
          <span className="brand-symbol">
            <Bot size={18} />
          </span>
          <span>
            jarvis<span className="brand-dot">.</span>
          </span>
        </a>
        <p>Intelligence that follows through.</p>
        <div>
          <a href="#why-jarvis">Why Jarvis</a>
          <a href="#how-it-works">How it works</a>
          <a href="#for-you">For you</a>
        </div>
      </footer>
      <WhatsAppToggle />
      {authOpen && (
        <AuthPanel mode={authMode} onModeChange={setAuthMode} onClose={() => setAuthOpen(false)} />
      )}
    </div>
  );
}

export default App;
