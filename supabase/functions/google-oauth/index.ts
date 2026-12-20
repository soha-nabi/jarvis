import { handleOptions, jsonResponse } from '../_shared/cors.ts';
import { encryptSecret } from '../_shared/crypto.ts';
import { GOOGLE_SCOPES } from '../_shared/google.ts';
import { getAuthenticatedUser, getServiceClient } from '../_shared/supabase.ts';

function getRedirectUri(req: Request): string {
  const configured = (Deno.env.get('GOOGLE_REDIRECT_URI') ?? '').trim();
  if (configured) return configured;
  const supabaseUrl = (Deno.env.get('SUPABASE_URL') ?? '').trim();
  if (supabaseUrl) return `${supabaseUrl}/functions/v1/google-oauth?callback=1`;
  return new URL(req.url).origin + '/functions/v1/google-oauth?callback=1';
}

Deno.serve(async (req) => {
  const options = handleOptions(req);
  if (options) return options;

  const url = new URL(req.url);
  const clientId = (Deno.env.get('GOOGLE_CLIENT_ID') ?? '').trim();
  const clientSecret = (Deno.env.get('GOOGLE_CLIENT_SECRET') ?? '').trim();
  const appUrl = (Deno.env.get('APP_URL') ?? 'http://localhost:5173').trim();

  // OAuth callback from Google
  if (req.method === 'GET' && url.searchParams.has('code')) {
    const code = url.searchParams.get('code') ?? '';
    const stateRaw = url.searchParams.get('state') ?? '';
    if (!code || !stateRaw) {
      return Response.redirect(`${appUrl}?oauth_error=missing_code`, 302);
    }

    try {
      const state = JSON.parse(atob(stateRaw));
      const ownerId = String(state.owner_id ?? '');
      if (!ownerId || !clientId || !clientSecret) {
        return Response.redirect(`${appUrl}?oauth_error=missing_config`, 302);
      }

      const tokenRes = await fetch('https://oauth2.googleapis.com/token', {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: new URLSearchParams({
          code,
          client_id: clientId,
          client_secret: clientSecret,
          redirect_uri: getRedirectUri(req),
          grant_type: 'authorization_code',
        }),
      });

      if (!tokenRes.ok) {
        return Response.redirect(`${appUrl}?oauth_error=token_exchange_failed`, 302);
      }

      const tokens = await tokenRes.json();
      const accessToken = String(tokens.access_token ?? '');
      const refreshToken = tokens.refresh_token ? String(tokens.refresh_token) : null;
      const expiresAt = new Date(Date.now() + Number(tokens.expires_in ?? 3600) * 1000).toISOString();

      let googleEmail: string | null = null;
      const profileRes = await fetch('https://www.googleapis.com/oauth2/v2/userinfo', {
        headers: { Authorization: `Bearer ${accessToken}` },
      });
      if (profileRes.ok) {
        const profile = await profileRes.json();
        googleEmail = profile.email ?? null;
      }

      const service = getServiceClient();
      const now = new Date().toISOString();

      await service.from('oauth_connections').upsert(
        {
          owner_id: ownerId,
          provider: 'google',
          google_email: googleEmail,
          scopes: String(tokens.scope ?? GOOGLE_SCOPES.join(' ')).split(/\s+/).filter(Boolean),
          access_token_encrypted: await encryptSecret(accessToken),
          refresh_token_encrypted: refreshToken ? await encryptSecret(refreshToken) : undefined,
          expires_at: expiresAt,
          updated_at: now,
        },
        { onConflict: 'owner_id,provider' }
      );

      for (const provider of ['google_calendar', 'gmail'] as const) {
        await service.from('integration_status').upsert(
          {
            owner_id: ownerId,
            provider,
            connected: true,
            account_label: googleEmail,
            scopes: GOOGLE_SCOPES,
            last_checked_at: now,
            last_error: null,
            updated_at: now,
          },
          { onConflict: 'owner_id,provider' }
        );
      }

      await service.from('personal_activity').insert({
        owner_id: ownerId,
        category: 'integration',
        title: `Connected Google Calendar & Gmail (${googleEmail ?? 'OAuth'})`,
      });

      return Response.redirect(`${appUrl}?oauth=google_connected`, 302);
    } catch {
      return Response.redirect(`${appUrl}?oauth_error=callback_exception`, 302);
    }
  }

  // Authenticated request to start Google OAuth flow
  const user = await getAuthenticatedUser(req);
  if (!user) return jsonResponse({ error: 'Unauthorized' }, 401);

  if (!clientId || !clientSecret) {
    return jsonResponse({
      ok: false,
      configured: false,
      error: 'GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are not configured in Supabase secrets.',
    });
  }

  const state = btoa(JSON.stringify({ owner_id: user.id, ts: Date.now() }));
  const authUrl = new URL('https://accounts.google.com/o/oauth2/v2/auth');
  authUrl.searchParams.set('client_id', clientId);
  authUrl.searchParams.set('redirect_uri', getRedirectUri(req));
  authUrl.searchParams.set('response_type', 'code');
  authUrl.searchParams.set('scope', GOOGLE_SCOPES.join(' '));
  authUrl.searchParams.set('access_type', 'offline');
  authUrl.searchParams.set('prompt', 'consent');
  authUrl.searchParams.set('state', state);

  return jsonResponse({ ok: true, configured: true, url: authUrl.toString() });
});
