import { handleOptions, jsonResponse } from '../_shared/cors.ts';
import { extractTasksFromText } from '../_shared/extractor.ts';
import { getAuthenticatedUser, getServiceClient } from '../_shared/supabase.ts';

Deno.serve(async (req) => {
  const options = handleOptions(req);
  if (options) return options;
  if (req.method !== 'POST') return jsonResponse({ error: 'Method not allowed' }, 405);

  try {
    const user = await getAuthenticatedUser(req);
    if (!user) return jsonResponse({ error: 'Unauthorized' }, 401);

    const body = await req.json();
    const text = String(body.text ?? '').trim();
    const save = body.save !== false;
    const source = ['manual', 'whatsapp', 'voice', 'screenshot', 'calendar', 'jarvis'].includes(
      String(body.source)
    )
      ? String(body.source)
      : 'manual';

    if (!text) return jsonResponse({ error: 'Text is required.' }, 400);

    const result = await extractTasksFromText(text);
    const saved: Array<{ kind: string; title: string }> = [];

    if (save) {
      const service = getServiceClient();

      for (const task of result.tasks) {
        if (task.category === 'memory') {
          await service.from('personal_notes').insert({
            owner_id: user.id,
            title: task.title,
            content: task.details,
            note_type: source === 'voice' ? 'voice' : source === 'screenshot' ? 'screenshot' : 'idea',
          });
          saved.push({ kind: 'note', title: task.title });
        } else if (task.category === 'goal') {
          await service.from('personal_goals').insert({
            owner_id: user.id,
            title: task.title,
            details: task.details,
            timeframe: 'this_month',
            status: 'active',
            progress: 0,
          });
          saved.push({ kind: 'goal', title: task.title });
        } else if (task.category === 'email_draft') {
          const { data: approval } = await service
            .from('approval_requests')
            .insert({
              owner_id: user.id,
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
            owner_id: user.id,
            to_email: task.email_to ?? 'pending@recipient.com',
            subject: task.email_subject ?? task.title,
            body: task.details,
            status: 'awaiting_approval',
            approval_id: approval?.id ?? null,
          });
          saved.push({ kind: 'email_approval', title: task.title });
        } else {
          const { data: commitment } = await service
            .from('personal_commitments')
            .insert({
              owner_id: user.id,
              title: task.title,
              details: task.details,
              priority: task.priority,
              status: 'planned',
              due_at: task.due_at,
              source,
            })
            .select('id')
            .single();

          saved.push({ kind: 'commitment', title: task.title });

          if (commitment?.id && task.due_at) {
            const dueMs = new Date(task.due_at).getTime();
            await service.from('scheduled_followups').insert([
              {
                owner_id: user.id,
                commitment_id: commitment.id,
                template_name: 'jarvis_commitment_reminder',
                template_approval_status: 'pending_meta_approval',
                scheduled_for: new Date(Math.max(Date.now() + 60_000, dueMs - 2 * 3_600_000)).toISOString(),
                payload: { title: task.title, due_at: task.due_at },
                status: 'awaiting_template_approval',
              },
              {
                owner_id: user.id,
                commitment_id: commitment.id,
                template_name: 'jarvis_completion_check',
                template_approval_status: 'pending_meta_approval',
                scheduled_for: new Date(Math.max(Date.now() + 120_000, dueMs + 3_600_000)).toISOString(),
                payload: { title: task.title, due_at: task.due_at },
                status: 'awaiting_template_approval',
              },
            ]);
          }
        }
      }

      await service.from('personal_activity').insert({
        owner_id: user.id,
        category: 'automation',
        title: `AI extracted ${saved.length} item${saved.length === 1 ? '' : 's'}`,
        details: `Engine: ${result.engine}`,
      });
    }

    return jsonResponse({ ok: true, ...result, saved });
  } catch (err) {
    return jsonResponse({ error: err instanceof Error ? err.message : 'Internal error' }, 500);
  }
});
