import { createClient, type SupabaseClient } from '@supabase/supabase-js';

const rawUrl = import.meta.env.VITE_SUPABASE_URL?.trim() ?? '';
const rawClientKey =
  import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY?.trim() ||
  import.meta.env.VITE_SUPABASE_ANON_KEY?.trim() ||
  '';

export function isValidHttpUrl(value: string): boolean {
  if (!value) return false;
  try {
    const parsed = new URL(value);
    return parsed.protocol === 'https:' || parsed.protocol === 'http:';
  } catch {
    return false;
  }
}

export const isSupabaseConfigured = Boolean(isValidHttpUrl(rawUrl) && rawClientKey);

export const supabaseConfigError =
  'Supabase is not connected yet. Add VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY (or VITE_SUPABASE_ANON_KEY) to your .env file and restart the dev server.';

const unconfiguredResult = async () => ({
  data: null,
  error: { message: supabaseConfigError },
});

function createFallbackQueryBuilder() {
  const builder = {
    select: () => builder,
    insert: () => builder,
    update: () => builder,
    delete: () => builder,
    eq: () => builder,
    order: () => builder,
    limit: () => builder,
    single: unconfiguredResult,
    maybeSingle: unconfiguredResult,
    then: (onFulfilled?: (value: { data: null; error: { message: string } }) => unknown) =>
      Promise.resolve({ data: null, error: { message: supabaseConfigError } }).then(onFulfilled),
  };
  return builder;
}

const fallbackClient = {
  auth: {
    getSession: async () => ({ data: { session: null }, error: null }),
    onAuthStateChange: () => ({ data: { subscription: { unsubscribe: () => undefined } } }),
    signInWithPassword: async () => ({
      data: { user: null, session: null },
      error: { message: supabaseConfigError },
    }),
    signUp: async () => ({
      data: { user: null, session: null },
      error: { message: supabaseConfigError },
    }),
    signOut: async () => ({ error: null }),
  },
  from: () => createFallbackQueryBuilder(),
};

export const supabase: SupabaseClient = isSupabaseConfigured
  ? createClient(rawUrl, rawClientKey)
  : (fallbackClient as unknown as SupabaseClient);
