import { useState, type FormEvent } from 'react';
import { ArrowUpRight, Bot, KeyRound, LockKeyhole, Mail, X } from 'lucide-react';
import { isSupabaseConfigured, supabase, supabaseConfigError } from '@/lib/supabase';

export type AuthMode = 'login' | 'signup';
type Feedback = { type: 'error' | 'success'; message: string } | null;

type AuthPanelProps = {
  mode: AuthMode;
  onModeChange: (mode: AuthMode) => void;
  onClose: () => void;
};

export function AuthPanel({ mode, onModeChange, onClose }: AuthPanelProps) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [feedback, setFeedback] = useState<Feedback>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFeedback(null);

    if (!isSupabaseConfigured) {
      setFeedback({ type: 'error', message: supabaseConfigError });
      return;
    }

    const trimmedEmail = email.trim();
    setIsSubmitting(true);

    try {
      if (mode === 'login') {
        const result = await supabase.auth.signInWithPassword({
          email: trimmedEmail,
          password,
        });

        if (result.error) {
          setFeedback({ type: 'error', message: result.error.message });
          return;
        }

        setFeedback({
          type: 'success',
          message: 'Welcome back. Your personal command center is ready.',
        });
        return;
      }

      const result = await supabase.auth.signUp({
        email: trimmedEmail,
        password,
        options: { emailRedirectTo: window.location.origin },
      });

      if (result.error) {
        setFeedback({ type: 'error', message: result.error.message });
        return;
      }

      const identities = result.data.user?.identities;
      if (result.data.user && Array.isArray(identities) && identities.length === 0) {
        setFeedback({
          type: 'error',
          message: 'An account with this email already exists. Try signing in instead.',
        });
        return;
      }

      if (!result.data.session) {
        setPassword('');
        setFeedback({
          type: 'success',
          message:
            'Account created! Check your email inbox to confirm your address, then sign in.',
        });
        return;
      }

      setFeedback({
        type: 'success',
        message: 'Your Jarvis workspace is ready to explore.',
      });
    } catch (error) {
      setFeedback({
        type: 'error',
        message: error instanceof Error ? error.message : 'Unable to reach authentication service.',
      });
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="auth-overlay" role="dialog" aria-modal="true" aria-labelledby="auth-title">
      <button className="overlay-dismiss" aria-label="Close sign in" onClick={onClose} />
      <section className="auth-panel">
        <button className="icon-button panel-close" aria-label="Close sign in" onClick={onClose}>
          <X size={18} />
        </button>
        <div className="auth-mark">
          <Bot size={20} strokeWidth={2.3} />
        </div>
        <p className="eyebrow">JARVIS WORKSPACE</p>
        <h2 id="auth-title">{mode === 'login' ? 'Welcome back.' : 'Start keeping up.'}</h2>
        <p className="auth-intro">
          {mode === 'login'
            ? 'Sign in to see what matters today.'
            : 'Give everything on your mind a place, a plan and a next step.'}
        </p>

        {!isSupabaseConfigured && (
          <p className="auth-config-banner">
            Supabase URL and publishable/anon key are not set yet. Configure <code>.env</code> to
            enable live sign in and sign up.
          </p>
        )}

        <form onSubmit={handleSubmit} className="auth-form">
          <label htmlFor="email">Email</label>
          <div className="input-wrap">
            <Mail size={17} />
            <input
              id="email"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="you@example.com"
              required
            />
          </div>
          <label htmlFor="password">Password</label>
          <div className="input-wrap">
            <KeyRound size={17} />
            <input
              id="password"
              type="password"
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="At least 6 characters"
              minLength={6}
              required
            />
          </div>
          {feedback && <p className={'auth-feedback ' + feedback.type}>{feedback.message}</p>}
          <button className="primary-button auth-submit" type="submit" disabled={isSubmitting}>
            {isSubmitting
              ? 'Opening your workspace...'
              : mode === 'login'
                ? 'Sign in to Jarvis'
                : 'Create workspace'}
            {!isSubmitting && <ArrowUpRight size={17} />}
          </button>
        </form>
        <p className="auth-switch">
          {mode === 'login' ? 'New to Jarvis?' : 'Already have a workspace?'}{' '}
          <button
            type="button"
            onClick={() => {
              setFeedback(null);
              onModeChange(mode === 'login' ? 'signup' : 'login');
            }}
          >
            {mode === 'login' ? 'Create an account' : 'Sign in'}
          </button>
        </p>
        <div className="secure-note">
          <LockKeyhole size={14} /> Your personal context stays private.
        </div>
      </section>
    </div>
  );
}
