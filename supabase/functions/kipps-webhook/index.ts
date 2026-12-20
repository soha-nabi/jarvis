import { handleOptions, jsonResponse } from '../_shared/cors.ts';
import { extractTasksFromText } from '../_shared/extractor.ts';
import { normalizePhoneE164, triggerKippsWorkflow } from '../_shared/kipps.ts';
import { getServiceClient } from '../_shared/supabase.ts';

// Called by Kipps.AI WhatsApp / Voice AI Agent "API Function"
// Configure in Kipps Dashboard -> Functions -> + Add Function -> API Function
// Auth header: x-kipps-secret: <KIPPS_WEBHOOK_SECRET>
Deno.serve(async (req) => {
  const options = handleOptions(req);
  if (options) return options;
  if (req.method !== 'POST') return jsonResponse({ error: 'Method not allowed' }, 405);

  const expectedSecret = (Deno.env.get('KIPPS_WEBHOOK_SECRET') ?? '').trim();
  if (expectedSecret) {
    const provided = req.headers.get('x-kipps-secret') ?? '';
    if (provided !== expectedSecret) {
      return jsonResponse({ error: 'Invalid webhook secret' }, 401);
    }
  }

  try {
    const payload = await req.json();
    const rawPhone = String(
      payload.phone ?? payload.sender_phone ?? payload.whatsapp_number ?? payload.from ?? ''
    );
    const phone = normalizePhoneE164(rawPhone);
    const message = String(payload.message ?? payload.text ?? payload.transcript ?? '').trim();
    const profileName = String(payload.profile_name ?? payload.name ?? '').trim();
    const source = payload.channel === 'voice' ? 'voice' : payload.image_url ? 'screenshot' : 'whatsapp';

    if (!phone || phone.length < 8) {
      return jsonResponse({ error: 'Valid sender phone number is required.' }, 400);
    }

    const service = getServiceClient();

    // 1. Check for account linking command: "LINK 123456"
    const linkMatch = message.match(/\bLINK\s+(\d{6})\b/i);
    if (linkMatch) {
      const code = linkMatch[1];
      const { data: pendingLink } = await service
        .from('whatsapp_links')
        .select('*')
        .eq('verification_code', code)
        .eq('status', 'pending')
        .maybeSingle();

      if (!pendingLink) {
        return jsonResponse({
          ok: false,
          reply: 'That verification code was not found or has already been used. Generate a new code in your JARVIS dashboard.',
        });
      }

      if (pendingLink.code_expires_at && new Date(pendingLink.code_expires_at).getTime() < Date.now()) {
        return jsonResponse({
          ok: false,
          reply: 'That verification code expired. Please generate a fresh code in your JARVIS dashboard.',
        });
      }

      const now = new Date().toISOString();
      await service
        .from('whatsapp_links')
        .update({
          phone_e164: phone,
          display_name: profileName || null,
          status: 'verified',
          verification_code: null,
          code_expires_at: null,
          verified_at: now,
          last_inbound_at: now,
          updated_at: now,
        })
        .eq('id', pendingLink.id);

      await service.from('kipps_contacts').upsert(
        {
          owner_id: pendingLink.owner_id,
          phone_e164: phone,
          first_name: profileName ? profileName.split(/\s+/)[0] : null,
          last_name: profileName ? profileName.split(/\s+/).slice(1).join(' ') || null : null,
          stage: 'onboarded',
          tags: ['jarvis_user', 'whatsapp_verified'],
          custom_fields: { verified_at: now, source: 'whatsapp_link' },
          updated_at: now,
        },
        { onConflict: 'owner_id' }
      );

      await service.from('personal_activity').insert({
        owner_id: pendingLink.owner_id,
        category: 'integration',
        title: `Verified WhatsApp link (+${phone})`,
        details: 'Identity mapped via Kipps sender metadata',
      });

      // Best-effort sync back to Kipps Workflow Trigger
      await triggerKippsWorkflow({
        phone,
        first_name: profileName ? profileName.split(/\s+/)[0] : undefined,
        stage: 'onboarded',
        tags: ['jarvis_user', 'whatsapp_verified'],
      });

      return jsonResponse({
        ok: true,
        linked: true,
        reply: 'Your WhatsApp is now securely linked to your JARVIS Personal Command Center. Send me tasks, voice notes, deadlines, or questions anytime.',
      });
    }

    // 2. Resolve multi-user owner from verified trusted Kipps sender metadata
    const { data: link } = await service
      .from('whatsapp_links')
      .select('owner_id, phone_e164')
      .eq('phone_e164', phone)
      .eq('status', 'verified')
      .maybeSingle();

    if (!link) {
      return jsonResponse({
        ok: false,
        linked: false,
        reply: 'This WhatsApp number is not linked to a JARVIS account yet. Sign in to JARVIS, open Settings → WhatsApp Link, generate a 6-digit code, and reply with "LINK <code>".',
      });
    }

    await service
      .from('whatsapp_links')
      .update({ last_inbound_at: new Date().toISOString() })
      .eq('owner_id', link.owner_id);

    if (!message) {
      return jsonResponse({ ok: true, reply: 'Got it! Send a task, deadline, idea, or question and I will organize it.' });
    }

    // 3. Extract structured tasks/commitments/intent
    const extraction = await extractTasksFromText(message);
    const createdItems: string[] = [];
    let approvalsCreated = 0;

    for (const task of extraction.tasks) {
      if (task.category === 'memory') {
        await service.from('personal_notes').insert({
          owner_id: link.owner_id,
          title: task.title,
          content: task.details,
          note_type: source === 'voice' ? 'voice' : source === 'screenshot' ? 'screenshot' : 'idea',
        });
        createdItems.push(`Memory: ${task.title}`);
      } else if (task.category === 'goal') {
        await service.from('personal_goals').insert({
          owner_id: link.owner_id,
          title: task.title,
          details: task.details,
          timeframe: 'this_month',
          status: 'active',
          progress: 0,
        });
        createdItems.push(`Goal: ${task.title}`);
      } else if (task.category === 'email_draft') {
        const { data: approval } = await service
          .from('approval_requests')
          .insert({
            owner_id: link.owner_id,
            action_type: 'send_email',
            title: task.title,
            summary: `Draft email awaiting approval${task.email_to ? ` to ${task.email_to}` : ''}`,
            payload: {
              to: task.email_to ?? '',
              subject: task.email_subject ?? task.title,
              body: task.details,
            },
            status: 'pending',
          })
          .select('id')
          .single();

        await service.from('email_drafts').insert({
          owner_id: link.owner_id,
          to_email: task.email_to ?? 'pending@recipient.com',
          subject: task.email_subject ?? task.title,
          body: task.details,
          status: 'awaiting_approval',
          approval_id: approval?.id ?? null,
        });
        approvalsCreated++;
        createdItems.push(`Approval needed (email): ${task.title}`);
      } else {
        const { data: commitment } = await service
          .from('personal_commitments')
          .insert({
            owner_id: link.owner_id,
            title: task.title,
            details: task.details,
            priority: task.priority,
            status: 'planned',
            due_at: task.due_at,
            source,
          })
          .select('id')
          .single();

        createdItems.push(`Commitment: ${task.title}`);

        // Schedule automated reminders (pending Meta approval honestly tracked)
        if (commitment?.id && task.due_at) {
          const dueMs = new Date(task.due_at).getTime();
          const reminderAt = new Date(Math.max(Date.now() + 60_000, dueMs - 2 * 3_600_000)).toISOString();
          const checkAt = new Date(Math.max(Date.now() + 120_000, dueMs + 3_600_000)).toISOString();
          await service.from('scheduled_followups').insert([
            {
              owner_id: link.owner_id,
              commitment_id: commitment.id,
              template_name: 'jarvis_commitment_reminder',
              template_approval_status: 'pending_meta_approval',
              scheduled_for: reminderAt,
              payload: { title: task.title, due_at: task.due_at },
              status: 'awaiting_template_approval',
            },
            {
              owner_id: link.owner_id,
              commitment_id: commitment.id,
              template_name: 'jarvis_completion_check',
              template_approval_status: 'pending_meta_approval',
              scheduled_for: checkAt,
              payload: { title: task.title, due_at: task.due_at },
              status: 'awaiting_template_approval',
            },
          ]);
        }

        if (task.needs_approval) {
          await service.from('approval_requests').insert({
            owner_id: link.owner_id,
            action_type: 'create_calendar_event',
            title: task.title,
            summary: `Confirm calendar scheduling for "${task.title}"`,
            payload: { title: task.title, due_at: task.due_at, commitment_id: commitment?.id ?? null },
            status: 'pending',
          });
          approvalsCreated++;
        }
      }
    }

    await service.from('personal_activity').insert({
      owner_id: link.owner_id,
      category: 'conversation',
      title: `Processed ${source} message`,
      details: `${extraction.summary} (${createdItems.length} item${createdItems.length === 1 ? '' : 's'})`,
    });

    await service.from('kipps_contacts').upsert(
      {
        owner_id: link.owner_id,
        phone_e164: phone,
        stage: approvalsCreated > 0 ? 'needs_attention' : 'active',
        custom_fields: {
          last_extracted_count: createdItems.length,
          last_extraction_engine: extraction.engine,
          last_message_at: new Date().toISOString(),
        },
        updated_at: new Date().toISOString(),
      },
      { onConflict: 'owner_id' }
    );

    return jsonResponse({
      ok: true,
      linked: true,
      engine: extraction.engine,
      created: createdItems,
      reply: `Saved to your JARVIS Command Center:\n- ${createdItems.join('\n- ')}${approvalsCreated ? `\n(${approvalsCreated} action awaiting your approval in the dashboard.)` : ''}`,
    });
  } catch (err) {
    return jsonResponse({ error: err instanceof Error ? err.message : 'Internal error' }, 500);
  }
});
