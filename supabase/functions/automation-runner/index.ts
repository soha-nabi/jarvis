import { handleOptions, jsonResponse } from '../_shared/cors.ts';
import { triggerKippsWorkflow } from '../_shared/kipps.ts';
import { getServiceClient } from '../_shared/supabase.ts';

// Invoked every 5 minutes by Supabase pg_cron (or manually with x-cron-secret header)
Deno.serve(async (req) => {
  const options = handleOptions(req);
  if (options) return options;

  const cronSecret = (Deno.env.get('CRON_SECRET') ?? '').trim();
  if (cronSecret) {
    const provided = req.headers.get('x-cron-secret') ?? '';
    if (provided !== cronSecret) return jsonResponse({ error: 'Unauthorized' }, 401);
  }

  try {
    const service = getServiceClient();
    const nowIso = new Date().toISOString();

    const { data: dueRows, error } = await service
      .from('scheduled_followups')
      .select('*')
      .in('status', ['scheduled', 'awaiting_webhook_config'])
      .lte('scheduled_for', nowIso)
      .order('scheduled_for', { ascending: true })
      .limit(50);

    if (error) return jsonResponse({ error: error.message }, 500);

    const summary = {
      checked: dueRows?.length ?? 0,
      sent: 0,
      awaiting_template_approval: 0,
      awaiting_webhook_config: 0,
      failed: 0,
    };

    for (const row of dueRows ?? []) {
      if (row.template_approval_status !== 'approved') {
        await service
          .from('scheduled_followups')
          .update({
            status: 'awaiting_template_approval',
            last_error: `Meta approval pending for template "${row.template_name}".`,
            updated_at: nowIso,
          })
          .eq('id', row.id);
        summary.awaiting_template_approval++;
        continue;
      }

      const { data: link } = await service
        .from('whatsapp_links')
        .select('phone_e164')
        .eq('owner_id', row.owner_id)
        .eq('status', 'verified')
        .maybeSingle();

      if (!link?.phone_e164) {
        await service
          .from('scheduled_followups')
          .update({
            status: 'failed',
            attempts: Number(row.attempts ?? 0) + 1,
            last_error: 'No verified WhatsApp number linked for this user.',
            updated_at: nowIso,
          })
          .eq('id', row.id);
        summary.failed++;
        continue;
      }

      const dispatch = await triggerKippsWorkflow(
        {
          phone: link.phone_e164,
          template_name: row.template_name,
          channel: row.channel,
          ...(row.payload ?? {}),
        },
        row.channel
      );

      if (!dispatch.configured) {
        await service
          .from('scheduled_followups')
          .update({
            status: 'awaiting_webhook_config',
            last_error: dispatch.error ?? 'Kipps webhook not configured.',
            updated_at: nowIso,
          })
          .eq('id', row.id);
        summary.awaiting_webhook_config++;
        continue;
      }

      if (dispatch.ok) {
        await service
          .from('scheduled_followups')
          .update({
            status: 'sent',
            attempts: Number(row.attempts ?? 0) + 1,
            sent_at: nowIso,
            last_error: null,
            updated_at: nowIso,
          })
          .eq('id', row.id);

        await service.from('personal_activity').insert({
          owner_id: row.owner_id,
          category: 'automation',
          title: `Sent ${row.template_name}`,
          details: `Dispatched via Kipps ${row.channel} workflow`,
        });
        summary.sent++;
      } else {
        await service
          .from('scheduled_followups')
          .update({
            status: 'failed',
            attempts: Number(row.attempts ?? 0) + 1,
            last_error: dispatch.error ?? 'Webhook dispatch failed',
            updated_at: nowIso,
          })
          .eq('id', row.id);
        summary.failed++;
      }
    }

    return jsonResponse({ ok: true, ...summary });
  } catch (err) {
    return jsonResponse({ error: err instanceof Error ? err.message : 'Internal error' }, 500);
  }
});
