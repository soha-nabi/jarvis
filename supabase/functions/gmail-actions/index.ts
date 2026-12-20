import { handleOptions, jsonResponse } from '../_shared/cors.ts';
import { getValidGoogleAccessToken } from '../_shared/google.ts';
import { getAuthenticatedUser, getServiceClient } from '../_shared/supabase.ts';

function encodeRfc2822Email(to: string, subject: string, body: string): string {
  const mime = [
    `To: ${to}`,
    `Subject: ${subject}`,
    'MIME-Version: 1.0',
    'Content-Type: text/plain; charset="UTF-8"',
    '',
    body,
  ].join('\r\n');
  return btoa(unescape(encodeURIComponent(mime)))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '');
}

Deno.serve(async (req) => {
  const options = handleOptions(req);
  if (options) return options;

  try {
    const user = await getAuthenticatedUser(req);
    if (!user) return jsonResponse({ error: 'Unauthorized' }, 401);

    const service = getServiceClient();
    const body = await req.json().catch(() => ({}));
    const action = String(body.action ?? 'list_drafts');

    if (action === 'draft') {
      const toEmail = String(body.to_email ?? '').trim();
      const subject = String(body.subject ?? '').trim();
      const emailBody = String(body.body ?? '').trim();
      if (!toEmail || !subject || !emailBody) {
        return jsonResponse({ error: 'to_email, subject, and body are required.' }, 400);
      }

      const { data: approval } = await service
        .from('approval_requests')
        .insert({
          owner_id: user.id,
          action_type: 'send_email',
          title: `Send email: ${subject}`,
          summary: `To ${toEmail}`,
          payload: { to: toEmail, subject, body: emailBody },
          status: 'pending',
        })
        .select('id')
        .single();

      let externalDraftId: string | null = null;
      try {
        const { accessToken } = await getValidGoogleAccessToken(service, user.id);
        const res = await fetch('https://gmail.googleapis.com/gmail/v1/users/me/drafts', {
          method: 'POST',
          headers: {
            Authorization: `Bearer ${accessToken}`,
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            message: { raw: encodeRfc2822Email(toEmail, subject, emailBody) },
          }),
        });
        if (res.ok) {
          const json = await res.json();
          externalDraftId = json.id ?? null;
        }
      } catch {
        // Store locally as draft awaiting Google OAuth & user approval
      }

      const { data: draft, error } = await service
        .from('email_drafts')
        .insert({
          owner_id: user.id,
          external_draft_id: externalDraftId,
          to_email: toEmail,
          subject,
          body: emailBody,
          status: 'awaiting_approval',
          approval_id: approval?.id ?? null,
        })
        .select('*')
        .single();

      if (error) return jsonResponse({ error: error.message }, 400);
      return jsonResponse({ ok: true, draft, approval_id: approval?.id ?? null });
    }

    if (action === 'list_messages') {
      const { accessToken } = await getValidGoogleAccessToken(service, user.id);
      const res = await fetch(
        'https://gmail.googleapis.com/gmail/v1/users/me/messages?maxResults=10',
        { headers: { Authorization: `Bearer ${accessToken}` } }
      );
      if (!res.ok) {
        return jsonResponse({ ok: false, error: `Gmail API returned ${res.status}` }, 502);
      }
      const data = await res.json();
      return jsonResponse({ ok: true, messages: data.messages ?? [] });
    }

    if (action === 'send_approved') {
      const draftId = String(body.draft_id ?? '');
      if (!draftId) return jsonResponse({ error: 'draft_id is required.' }, 400);

      const { data: draft } = await service
        .from('email_drafts')
        .select('*')
        .eq('id', draftId)
        .eq('owner_id', user.id)
        .single();

      if (!draft) return jsonResponse({ error: 'Draft not found.' }, 404);
      if (!draft.approval_id) {
        return jsonResponse({ error: 'This draft has no approval record.' }, 403);
      }

      const { data: approval } = await service
        .from('approval_requests')
        .select('status')
        .eq('id', draft.approval_id)
        .eq('owner_id', user.id)
        .single();

      if (!approval || approval.status !== 'approved') {
        return jsonResponse({ error: 'Explicit user approval is required before sending email.' }, 403);
      }

      const { accessToken } = await getValidGoogleAccessToken(service, user.id);
      const res = await fetch('https://gmail.googleapis.com/gmail/v1/users/me/messages/send', {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${accessToken}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          raw: encodeRfc2822Email(draft.to_email, draft.subject, draft.body),
        }),
      });

      if (!res.ok) {
        const errText = await res.text();
        await service.from('email_drafts').update({ status: 'failed' }).eq('id', draft.id);
        return jsonResponse({ ok: false, error: `Gmail send failed (${res.status}): ${errText}` }, 502);
      }

      const sent = await res.json();
      await service
        .from('email_drafts')
        .update({ status: 'sent', external_message_id: sent.id ?? null, updated_at: new Date().toISOString() })
        .eq('id', draft.id);

      await service
        .from('approval_requests')
        .update({ status: 'executed', executed_at: new Date().toISOString(), result: sent })
        .eq('id', draft.approval_id);

      await service.from('personal_activity').insert({
        owner_id: user.id,
        category: 'conversation',
        title: `Sent approved email: ${draft.subject}`,
        details: `To ${draft.to_email}`,
      });

      return jsonResponse({ ok: true, sent });
    }

    const { data: drafts } = await service
      .from('email_drafts')
      .select('*')
      .eq('owner_id', user.id)
      .order('created_at', { ascending: false });

    return jsonResponse({ ok: true, drafts: drafts ?? [] });
  } catch (err) {
    return jsonResponse({ error: err instanceof Error ? err.message : 'Internal error' }, 500);
  }
});
