import { decryptSecret, encryptSecret } from './crypto.ts';
import type { SupabaseClient } from 'https://esm.sh/@supabase/supabase-js@2.57.4';

export const GOOGLE_SCOPES = [
  'openid',
  'email',
  'https://www.googleapis.com/auth/calendar.events',
  'https://www.googleapis.com/auth/calendar.readonly',
  'https://www.googleapis.com/auth/gmail.readonly',
  'https://www.googleapis.com/auth/gmail.compose',
  'https://www.googleapis.com/auth/gmail.send',
];

export async function getValidGoogleAccessToken(
  service: SupabaseClient,
  ownerId: string
): Promise<{ accessToken: string; googleEmail: string | null }> {
  const { data: conn, error } = await service
    .from('oauth_connections')
    .select('access_token_encrypted, refresh_token_encrypted, expires_at, google_email')
    .eq('owner_id', ownerId)
    .eq('provider', 'google')
    .maybeSingle();

  if (error || !conn || !conn.access_token_encrypted) {
    throw new Error('Google account is not connected for this user.');
  }

  const expiresAtMs = conn.expires_at ? new Date(conn.expires_at).getTime() : 0;
  if (expiresAtMs > Date.now() + 60_000) {
    return {
      accessToken: await decryptSecret(conn.access_token_encrypted),
      googleEmail: conn.google_email,
    };
  }

  if (!conn.refresh_token_encrypted) {
    throw new Error('Google OAuth token expired and no refresh token is stored. Please reconnect Google.');
  }

  const clientId = Deno.env.get('GOOGLE_CLIENT_ID') ?? '';
  const clientSecret = Deno.env.get('GOOGLE_CLIENT_SECRET') ?? '';
  if (!clientId || !clientSecret) {
    throw new Error('GOOGLE_CLIENT_ID or GOOGLE_CLIENT_SECRET is not configured.');
  }

  const refreshToken = await decryptSecret(conn.refresh_token_encrypted);
  const res = await fetch('https://oauth2.googleapis.com/token', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({
      client_id: clientId,
      client_secret: clientSecret,
      refresh_token: refreshToken,
      grant_type: 'refresh_token',
    }),
  });

  if (!res.ok) {
    throw new Error(`Google token refresh failed (${res.status}). Please reconnect Google.`);
  }

  const tokens = await res.json();
  const newExpires = new Date(Date.now() + Number(tokens.expires_in ?? 3600) * 1000).toISOString();
  const encryptedAccess = await encryptSecret(String(tokens.access_token));

  await service
    .from('oauth_connections')
    .update({
      access_token_encrypted: encryptedAccess,
      expires_at: newExpires,
      updated_at: new Date().toISOString(),
    })
    .eq('owner_id', ownerId)
    .eq('provider', 'google');

  return { accessToken: String(tokens.access_token), googleEmail: conn.google_email };
}
