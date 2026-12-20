import { handleOptions, jsonResponse } from '../_shared/cors.ts';
import { getAuthenticatedUser, getServiceClient } from '../_shared/supabase.ts';
import { normalizePhoneE164 } from '../_shared/kipps.ts';

function generateCode(): string {
  const bytes = new Uint32Array(1);
  crypto.getRandomValues(bytes);
  return String(100000 + (bytes[0] % 900000));
}

Deno.serve(async (req) => {
  const options = handleOptions(req);
  if (options) return options;

  try {
    const user = await getAuthenticatedUser(req);
    if (!user) return jsonResponse({ error: 'Unauthorized' }, 401);

    const service = getServiceClient();
    const body = req.method === 'POST' ? await req.json().catch(() => ({})) : {};
    const action = String(body.action ?? 'generate_code');

    if (action === 'revoke') {
      const { error } = await service
        .from('whatsapp_links')
        .update({
          status: 'revoked',
          verification_code: null,
          code_expires_at: null,
          updated_at: new Date().toISOString(),
        })
        .eq('owner_id', user.id);

      if (error) return jsonResponse({ error: error.message }, 400);
      await service.from('personal_activity').insert({
        owner_id: user.id,
        category: 'integration',
        title: 'Revoked WhatsApp account link',
      });
      return jsonResponse({ ok: true, status: 'revoked' });
    }

    if (action === 'direct_verify' && typeof body.phone === 'string') {
      const phone = normalizePhoneE164(body.phone);
      if (phone.length < 8) {
        return jsonResponse({ error: 'Enter a valid phone number with country code.' }, 400);
      }

      const { data: conflict } = await service
        .from('whatsapp_links')
        .select('owner_id')
        .eq('phone_e164', phone)
        .eq('status', 'verified')
        .neq('owner_id', user.id)
        .maybeSingle();

      if (conflict) {
        return jsonResponse({ error: 'This phone number is already linked to another account.' }, 409);
      }

      const now = new Date().toISOString();
      const code = generateCode();
      const expiresAt = new Date(Date.now() + 15 * 60_000).toISOString();
      const { data, error } = await service
        .from('whatsapp_links')
        .upsert(
          {
            owner_id: user.id,
            phone_e164: phone,
            verification_code: code,
            code_expires_at: expiresAt,
            status: 'pending',
            updated_at: now,
          },
          { onConflict: 'owner_id' }
        )
        .select('*')
        .single();

      if (error) return jsonResponse({ error: error.message }, 400);
      return jsonResponse({
        ok: true,
        link: data,
        instructions: `Send "LINK ${code}" to the JARVIS WhatsApp number to complete cryptographic sender verification.`,
      });
    }

    const code = generateCode();
    const expiresAt = new Date(Date.now() + 15 * 60_000).toISOString();

    const { data, error } = await service
      .from('whatsapp_links')
      .upsert(
        {
          owner_id: user.id,
          verification_code: code,
          code_expires_at: expiresAt,
          status: 'pending',
          updated_at: new Date().toISOString(),
        },
        { onConflict: 'owner_id' }
      )
      .select('*')
      .single();

    if (error) return jsonResponse({ error: error.message }, 400);

    return jsonResponse({
      ok: true,
      link: data,
      instructions: `Send "LINK ${code}" from your WhatsApp number to verify ownership.`,
    });
  } catch (err) {
    return jsonResponse({ error: err instanceof Error ? err.message : 'Internal error' }, 500);
  }
});
