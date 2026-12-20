import { handleOptions, jsonResponse } from '../_shared/cors.ts';
import {
  normalizePhoneE164,
  triggerKippsWorkflow,
  verifyKippsCredentials,
} from '../_shared/kipps.ts';
import { getAuthenticatedUser, getServiceClient } from '../_shared/supabase.ts';

Deno.serve(async (req) => {
  const options = handleOptions(req);
  if (options) return options;

  try {
    const user = await getAuthenticatedUser(req);
    if (!user) return jsonResponse({ error: 'Unauthorized' }, 401);

    const service = getServiceClient();
    const body = await req.json().catch(() => ({}));
    const action = String(body.action ?? 'sync_contact');

    if (action === 'test_credentials') {
      const check = await verifyKippsCredentials();
      await service.from('integration_status').upsert(
        {
          owner_id: user.id,
          provider: 'kipps_whatsapp',
          connected: check.ok,
          account_label: check.ok ? 'Kipps Developer API' : null,
          last_checked_at: new Date().toISOString(),
          last_error: check.ok ? null : check.message,
          updated_at: new Date().toISOString(),
        },
        { onConflict: 'owner_id,provider' }
      );
      return jsonResponse(check, check.ok ? 200 : 200);
    }

    const { data: link } = await service
      .from('whatsapp_links')
      .select('phone_e164, display_name')
      .eq('owner_id', user.id)
      .maybeSingle();

    const phone = normalizePhoneE164(String(body.phone ?? link?.phone_e164 ?? ''));
    if (!phone || phone.length < 8) {
      return jsonResponse({
        ok: false,
        error: 'Provide a valid phone number (with country code) or link your WhatsApp number first.',
      }, 400);
    }

    const stage = String(body.stage ?? 'active');
    const tags = Array.isArray(body.tags) ? body.tags.map(String) : ['jarvis_user'];
    const customFields =
      body.custom_fields && typeof body.custom_fields === 'object' ? body.custom_fields : {};
    const channel: 'whatsapp' | 'voice_fallback' =
      body.channel === 'voice_fallback' ? 'voice_fallback' : 'whatsapp';

    const dispatch = await triggerKippsWorkflow(
      {
        phone,
        first_name: body.first_name ?? (link?.display_name?.split(/\s+/)[0] || undefined),
        last_name: body.last_name ?? undefined,
        email: body.email ?? user.email ?? undefined,
        stage,
        tags,
        template_name: body.template_name ?? undefined,
        channel,
        ...customFields,
      },
      channel
    );

    const now = new Date().toISOString();
    const syncStatus = !dispatch.configured ? 'unconfigured' : dispatch.ok ? 'synced' : 'failed';

    const { data: contact } = await service
      .from('kipps_contacts')
      .upsert(
        {
          owner_id: user.id,
          phone_e164: phone,
          first_name: body.first_name ?? (link?.display_name?.split(/\s+/)[0] || null),
          last_name: body.last_name ?? null,
          email: body.email ?? user.email ?? null,
          stage,
          tags,
          custom_fields: customFields,
          last_synced_at: dispatch.ok ? now : null,
          last_sync_status: syncStatus,
          last_sync_error: dispatch.ok ? null : dispatch.error ?? null,
          updated_at: now,
        },
        { onConflict: 'owner_id' }
      )
      .select('*')
      .single();

    await service.from('personal_activity').insert({
      owner_id: user.id,
      category: 'integration',
      title: `Kipps CRM sync (${stage}) — ${syncStatus}`,
      details: dispatch.ok
        ? `Triggered ${channel} workflow for +${phone}`
        : dispatch.error ?? 'Kipps webhook not configured',
    });

    return jsonResponse({
      ok: dispatch.ok,
      configured: dispatch.configured,
      sync_status: syncStatus,
      contact,
      error: dispatch.error ?? null,
      response: dispatch.body ?? null,
    });
  } catch (err) {
    return jsonResponse({ error: err instanceof Error ? err.message : 'Internal error' }, 500);
  }
});
