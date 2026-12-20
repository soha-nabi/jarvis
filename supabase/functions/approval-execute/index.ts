import { handleOptions, jsonResponse } from '../_shared/cors.ts';
import { triggerKippsWorkflow } from '../_shared/kipps.ts';
import { getAuthenticatedUser, getServiceClient } from '../_shared/supabase.ts';

Deno.serve(async (req) => {
  const options = handleOptions(req);
  if (options) return options;
  if (req.method !== 'POST') return jsonResponse({ error: 'Method not allowed' }, 405);

  try {
    const user = await getAuthenticatedUser(req);
    if (!user) return jsonResponse({ error: 'Unauthorized' }, 401);

    const body = await req.json();
    const approvalId = String(body.approval_id ?? '');
    const decision = String(body.decision ?? '');
    if (!approvalId || !['approve', 'reject'].includes(decision)) {
      return jsonResponse({ error: 'approval_id and decision (approve|reject) are required.' }, 400);
    }

    const service = getServiceClient();
    const { data: approval } = await service
      .from('approval_requests')
      .select('*')
      .eq('id', approvalId)
      .eq('owner_id', user.id)
      .single();

    if (!approval) return jsonResponse({ error: 'Approval request not found.' }, 404);

    const now = new Date().toISOString();
    if (decision === 'reject') {
      await service
        .from('approval_requests')
        .update({ status: 'rejected', decided_at: now, updated_at: now })
        .eq('id', approvalId);

      if (approval.action_type === 'send_email') {
        await service
          .from('email_drafts')
          .update({ status: 'discarded', updated_at: now })
          .eq('approval_id', approvalId);
      }

      await service.from('personal_activity').insert({
        owner_id: user.id,
        category: 'automation',
        title: `Rejected action: ${approval.title}`,
      });

      return jsonResponse({ ok: true, status: 'rejected' });
    }

    await service
      .from('approval_requests')
      .update({ status: 'approved', decided_at: now, updated_at: now })
      .eq('id', approvalId);

    let executionStatus: 'approved' | 'executed' | 'failed' = 'approved';
    let executionResult: unknown = null;
    let errorMessage: string | null = null;

    if (approval.action_type === 'crm_stage_change' || approval.action_type === 'voice_call' || approval.action_type === 'send_whatsapp_template') {
      const { data: link } = await service
        .from('whatsapp_links')
        .select('phone_e164')
        .eq('owner_id', user.id)
        .eq('status', 'verified')
        .maybeSingle();

      const phone = String(approval.payload?.phone ?? link?.phone_e164 ?? '');
      if (phone) {
        const channel = approval.action_type === 'voice_call' ? 'voice_fallback' : 'whatsapp';
        const res = await triggerKippsWorkflow({ phone, ...(approval.payload ?? {}) }, channel);
        executionResult = res;
        executionStatus = res.ok ? 'executed' : 'failed';
        errorMessage = res.error ?? null;
      } else {
        executionStatus = 'failed';
        errorMessage = 'No verified WhatsApp phone number linked.';
      }
    } else if (approval.action_type === 'create_calendar_event' || approval.action_type === 'reschedule_event') {
      const startAt = String(approval.payload?.start_at ?? approval.payload?.due_at ?? new Date(Date.now() + 86_400_000).toISOString());
      const endAt = String(approval.payload?.end_at ?? new Date(new Date(startAt).getTime() + 30 * 60_000).toISOString());
      const { data: event } = await service
        .from('calendar_events')
        .insert({
          owner_id: user.id,
          commitment_id: approval.payload?.commitment_id ?? null,
          title: String(approval.payload?.title ?? approval.title),
          start_at: startAt,
          end_at: endAt,
          source: 'jarvis',
        })
        .select('*')
        .single();
      executionResult = event;
      executionStatus = 'executed';
    }

    await service
      .from('approval_requests')
      .update({
        status: executionStatus,
        result: executionResult,
        error_message: errorMessage,
        executed_at: executionStatus === 'executed' ? new Date().toISOString() : null,
        updated_at: new Date().toISOString(),
      })
      .eq('id', approvalId);

    await service.from('personal_activity').insert({
      owner_id: user.id,
      category: 'automation',
      title: `Approved action: ${approval.title} (${executionStatus})`,
      details: errorMessage ?? undefined,
    });

    return jsonResponse({ ok: true, status: executionStatus, result: executionResult, error: errorMessage });
  } catch (err) {
    return jsonResponse({ error: err instanceof Error ? err.message : 'Internal error' }, 500);
  }
});
