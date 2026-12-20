import { handleOptions, jsonResponse } from '../_shared/cors.ts';
import { getValidGoogleAccessToken } from '../_shared/google.ts';
import { getAuthenticatedUser, getServiceClient } from '../_shared/supabase.ts';

function eventsOverlap(aStart: string, aEnd: string, bStart: string, bEnd: string): boolean {
  return new Date(aStart).getTime() < new Date(bEnd).getTime() &&
    new Date(bStart).getTime() < new Date(aEnd).getTime();
}

Deno.serve(async (req) => {
  const options = handleOptions(req);
  if (options) return options;

  try {
    const user = await getAuthenticatedUser(req);
    if (!user) return jsonResponse({ error: 'Unauthorized' }, 401);

    const service = getServiceClient();
    const body = await req.json().catch(() => ({}));
    const action = String(body.action ?? 'sync');

    if (action === 'check_conflicts') {
      const startAt = String(body.start_at ?? '');
      const endAt = String(body.end_at ?? '');
      if (!startAt || !endAt) {
        return jsonResponse({ error: 'start_at and end_at are required.' }, 400);
      }

      const { data: events } = await service
        .from('calendar_events')
        .select('*')
        .eq('owner_id', user.id)
        .neq('status', 'cancelled');

      const conflicts = (events ?? []).filter((e) => eventsOverlap(startAt, endAt, e.start_at, e.end_at));
      return jsonResponse({ ok: true, has_conflict: conflicts.length > 0, conflicts });
    }

    if (action === 'sync') {
      const { accessToken } = await getValidGoogleAccessToken(service, user.id);
      const timeMin = new Date(Date.now() - 24 * 3_600_000).toISOString();
      const timeMax = new Date(Date.now() + 14 * 86_400_000).toISOString();

      const res = await fetch(
        `https://www.googleapis.com/calendar/v3/calendars/primary/events?singleEvents=true&orderBy=startTime&timeMin=${encodeURIComponent(timeMin)}&timeMax=${encodeURIComponent(timeMax)}&maxResults=50`,
        { headers: { Authorization: `Bearer ${accessToken}` } }
      );

      if (!res.ok) {
        return jsonResponse({ ok: false, error: `Google Calendar API returned ${res.status}` }, 502);
      }

      const data = await res.json();
      const items = Array.isArray(data.items) ? data.items : [];
      let synced = 0;

      for (const item of items) {
        const start = item.start?.dateTime ?? (item.start?.date ? `${item.start.date}T09:00:00.000Z` : null);
        const end = item.end?.dateTime ?? (item.end?.date ? `${item.end.date}T10:00:00.000Z` : null);
        if (!start || !end) continue;

        await service.from('calendar_events').upsert(
          {
            owner_id: user.id,
            external_event_id: item.id,
            title: item.summary ?? 'Untitled event',
            description: item.description ?? null,
            start_at: start,
            end_at: end,
            meeting_link: item.hangoutLink ?? null,
            source: 'google_calendar',
            status: item.status === 'cancelled' ? 'cancelled' : 'confirmed',
            updated_at: new Date().toISOString(),
          },
          { onConflict: 'owner_id' }
        ).catch(() => undefined);
        synced++;
      }

      await service.from('personal_activity').insert({
        owner_id: user.id,
        category: 'calendar',
        title: `Synced ${synced} Google Calendar events`,
      });

      return jsonResponse({ ok: true, synced, events: items });
    }

    if (action === 'create_event') {
      const title = String(body.title ?? '').trim();
      const startAt = String(body.start_at ?? '');
      const endAt = String(body.end_at ?? '');
      const timezone = String(body.timezone ?? 'Asia/Kolkata');
      if (!title || !startAt || !endAt) {
        return jsonResponse({ error: 'title, start_at, and end_at are required.' }, 400);
      }

      const { data: existing } = await service
        .from('calendar_events')
        .select('*')
        .eq('owner_id', user.id)
        .neq('status', 'cancelled');

      const conflicts = (existing ?? []).filter((e) => eventsOverlap(startAt, endAt, e.start_at, e.end_at));

      let externalEventId: string | null = null;
      let meetingLink: string | null = null;
      let source: 'google_calendar' | 'jarvis' = 'jarvis';

      try {
        const { accessToken } = await getValidGoogleAccessToken(service, user.id);
        const gRes = await fetch('https://www.googleapis.com/calendar/v3/calendars/primary/events', {
          method: 'POST',
          headers: {
            Authorization: `Bearer ${accessToken}`,
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            summary: title,
            description: body.description ?? 'Scheduled by JARVIS',
            start: { dateTime: startAt, timeZone: timezone },
            end: { dateTime: endAt, timeZone: timezone },
          }),
        });
        if (gRes.ok) {
          const created = await gRes.json();
          externalEventId = created.id ?? null;
          meetingLink = created.hangoutLink ?? null;
          source = 'google_calendar';
        }
      } catch {
        // Google not connected — save locally in JARVIS calendar_events transparently
      }

      const { data: saved, error } = await service
        .from('calendar_events')
        .insert({
          owner_id: user.id,
          external_event_id: externalEventId,
          commitment_id: body.commitment_id ?? null,
          title,
          description: body.description ?? null,
          start_at: startAt,
          end_at: endAt,
          timezone,
          meeting_link: meetingLink,
          source,
          has_conflict: conflicts.length > 0,
        })
        .select('*')
        .single();

      if (error) return jsonResponse({ error: error.message }, 400);

      await service.from('personal_activity').insert({
        owner_id: user.id,
        category: 'calendar',
        title: `Scheduled event: ${title}`,
        details: conflicts.length > 0
          ? `Conflict detected with ${conflicts.length} existing event(s)`
          : source === 'google_calendar'
            ? 'Synced to Google Calendar'
            : 'Saved locally (Google Calendar not connected)',
      });

      return jsonResponse({
        ok: true,
        event: saved,
        source,
        has_conflict: conflicts.length > 0,
        conflicts,
      });
    }

    return jsonResponse({ error: `Unsupported action: ${action}` }, 400);
  } catch (err) {
    return jsonResponse({ error: err instanceof Error ? err.message : 'Internal error' }, 500);
  }
});
