import { handleOptions, jsonResponse } from '../_shared/cors.ts';
import { getAuthenticatedUser, getServiceClient } from '../_shared/supabase.ts';

type SearchHit = {
  title: string;
  url: string;
  summary: string;
  score: number | null;
  provider: 'tavily' | 'linkup';
};

Deno.serve(async (req) => {
  const options = handleOptions(req);
  if (options) return options;
  if (req.method !== 'POST') return jsonResponse({ error: 'Method not allowed' }, 405);

  try {
    const user = await getAuthenticatedUser(req);
    if (!user) return jsonResponse({ error: 'Unauthorized' }, 401);

    const body = await req.json();
    const query = String(body.query ?? '').trim();
    const category = ['hackathon', 'grant', 'scholarship', 'job', 'internship', 'event', 'general'].includes(
      String(body.category)
    )
      ? String(body.category)
      : 'general';
    const save = body.save !== false;

    if (!query) return jsonResponse({ error: 'Search query is required.' }, 400);

    const tavilyKey = (Deno.env.get('TAVILY_API_KEY') ?? '').trim();
    const linkupKey = (Deno.env.get('LINKUP_API_KEY') ?? '').trim();

    if (!tavilyKey && !linkupKey) {
      return jsonResponse({
        ok: false,
        configured: false,
        error: 'Live web search requires TAVILY_API_KEY or LINKUP_API_KEY in Supabase Edge Function secrets.',
      });
    }

    let hits: SearchHit[] = [];

    if (tavilyKey) {
      const res = await fetch('https://api.tavily.com/search', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          api_key: tavilyKey,
          query,
          search_depth: 'basic',
          max_results: 6,
        }),
      });
      if (!res.ok) {
        return jsonResponse({ ok: false, configured: true, error: `Tavily API returned ${res.status}` }, 502);
      }
      const data = await res.json();
      hits = (data.results ?? []).map((item: Record<string, unknown>) => ({
        title: String(item.title ?? query),
        url: String(item.url ?? ''),
        summary: String(item.content ?? '').slice(0, 320),
        score: typeof item.score === 'number' ? item.score : null,
        provider: 'tavily' as const,
      })).filter((h: SearchHit) => Boolean(h.url));
    } else if (linkupKey) {
      const res = await fetch('https://api.linkup.so/v1/search', {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${linkupKey}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ q: query, depth: 'standard', outputType: 'searchResults' }),
      });
      if (!res.ok) {
        return jsonResponse({ ok: false, configured: true, error: `Linkup API returned ${res.status}` }, 502);
      }
      const data = await res.json();
      hits = (data.results ?? []).slice(0, 6).map((item: Record<string, unknown>) => ({
        title: String(item.name ?? item.title ?? query),
        url: String(item.url ?? ''),
        summary: String(item.content ?? '').slice(0, 320),
        score: null,
        provider: 'linkup' as const,
      })).filter((h: SearchHit) => Boolean(h.url));
    }

    const service = getServiceClient();
    if (save && hits.length > 0) {
      await service.from('opportunities').insert(
        hits.map((h) => ({
          owner_id: user.id,
          title: h.title,
          summary: h.summary,
          url: h.url,
          source_provider: h.provider,
          category,
          status: 'new',
          relevance_score: h.score,
        }))
      );

      await service.from('personal_activity').insert({
        owner_id: user.id,
        category: 'automation',
        title: `Discovered ${hits.length} live opportunities`,
        details: `Query: "${query}"`,
      });
    }

    return jsonResponse({ ok: true, configured: true, results: hits });
  } catch (err) {
    return jsonResponse({ error: err instanceof Error ? err.message : 'Internal error' }, 500);
  }
});
