export type ExtractedTask = {
  title: string;
  details: string;
  priority: 'low' | 'normal' | 'high';
  due_at: string | null;
  category: 'commitment' | 'appointment' | 'goal' | 'memory' | 'email_draft' | 'search';
  needs_approval: boolean;
  email_to?: string;
  email_subject?: string;
  search_query?: string;
};

export type ExtractionResult = {
  engine: 'openai' | 'gemini' | 'deterministic';
  tasks: ExtractedTask[];
  summary: string;
};

const DAY_NAMES = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday'];

function parseRelativeDate(text: string, now = new Date()): string | null {
  const lower = text.toLowerCase();
  const base = new Date(now);
  base.setHours(18, 0, 0, 0);

  if (/\btonight\b|\btoday\b/.test(lower)) {
    base.setHours(21, 0, 0, 0);
    return base.toISOString();
  }
  if (/\btomorrow\b|\bkal\b/.test(lower)) {
    base.setDate(base.getDate() + 1);
    return base.toISOString();
  }
  const inDays = lower.match(/\bin\s+(\d+)\s+days?\b/);
  if (inDays) {
    base.setDate(base.getDate() + Number(inDays[1]));
    return base.toISOString();
  }
  for (let i = 0; i < DAY_NAMES.length; i++) {
    const regex = new RegExp(`\\b(?:on\\s+)?${DAY_NAMES[i]}\\b`);
    if (regex.test(lower)) {
      const diff = (i - base.getDay() + 7) % 7 || 7;
      base.setDate(base.getDate() + diff);
      return base.toISOString();
    }
  }
  const iso = text.match(/\b(20\d{2}-\d{2}-\d{2})\b/);
  if (iso) {
    return new Date(`${iso[1]}T18:00:00.000Z`).toISOString();
  }
  return null;
}

function deterministicExtract(text: string): ExtractionResult {
  const trimmed = text.trim();
  const clauses = trimmed
    .split(/(?:[;\n]|\band\b|\bthen\b|\balso\b|,\s*(?=(?:i\s+have|remind|send|email|book|schedule|call|submit|prepare|finish|reply|search|find|remember)))/i)
    .map((c) => c.trim().replace(/^[.,\-•]+|[.,]+$/g, '').trim())
    .filter((c) => c.length >= 4);

  const tasks: ExtractedTask[] = [];

  for (const clause of clauses.length ? clauses : [trimmed]) {
    const cl = clause.toLowerCase();
    const dueAt = parseRelativeDate(clause);
    const priority: ExtractedTask['priority'] =
      /\burgent|asap|critical|interview|deadline|tonight|important|exam|submit\b/.test(cl)
        ? 'high'
        : /\blater|someday|maybe|whenever\b/.test(cl)
          ? 'low'
          : 'normal';

    const emailMatch = clause.match(/\b([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})\b/);
    if (emailMatch || /\b(email|mail)\b/.test(cl)) {
      tasks.push({
        title: clause.slice(0, 110),
        details: clause,
        priority,
        due_at: dueAt,
        category: 'email_draft',
        needs_approval: true,
        email_to: emailMatch?.[1],
        email_subject: `Follow-up: ${clause.slice(0, 48)}`,
      });
      continue;
    }

    if (/\b(search|look up|find opportunities|hackathon|scholarship|grant|internship)\b/.test(cl)) {
      tasks.push({
        title: clause.slice(0, 110),
        details: clause,
        priority,
        due_at: dueAt,
        category: 'search',
        needs_approval: false,
        search_query: clause,
      });
      continue;
    }

    if (/\b(meeting|interview|call|appointment|schedule|book|reschedule)\b/.test(cl)) {
      tasks.push({
        title: clause.slice(0, 110),
        details: clause,
        priority,
        due_at: dueAt,
        category: 'appointment',
        needs_approval: /\breschedule|book\b/.test(cl),
      });
      continue;
    }

    if (/\b(remember|note|idea|save this)\b/.test(cl) && !/\bremind\b/.test(cl)) {
      tasks.push({
        title: clause.slice(0, 110),
        details: clause,
        priority,
        due_at: null,
        category: 'memory',
        needs_approval: false,
      });
      continue;
    }

    if (/\b(goal|habit|every day|daily|weekly|monthly)\b/.test(cl)) {
      tasks.push({
        title: clause.slice(0, 110),
        details: clause,
        priority,
        due_at: dueAt,
        category: 'goal',
        needs_approval: false,
      });
      continue;
    }

    tasks.push({
      title: clause.slice(0, 110),
      details: clause,
      priority,
      due_at: dueAt,
      category: 'commitment',
      needs_approval: false,
    });
  }

  return {
    engine: 'deterministic',
    tasks,
    summary: `Extracted ${tasks.length} structured item${tasks.length === 1 ? '' : 's'} using rule-based parser (add OPENAI_API_KEY or GEMINI_API_KEY for LLM extraction).`,
  };
}

export async function extractTasksFromText(text: string): Promise<ExtractionResult> {
  const openaiKey = (Deno.env.get('OPENAI_API_KEY') ?? '').trim();
  const geminiKey = (Deno.env.get('GEMINI_API_KEY') ?? '').trim();
  const nowIso = new Date().toISOString();

  const systemPrompt = `Extract structured personal tasks, commitments, appointments, goals, memories, email drafts, or web searches from the user's message.
Current ISO time: ${nowIso}.
Return STRICT JSON:
{
  "summary": "one short sentence",
  "tasks": [
    {
      "title": "short action title",
      "details": "concise context",
      "priority": "low" | "normal" | "high",
      "due_at": "ISO-8601 string or null",
      "category": "commitment" | "appointment" | "goal" | "memory" | "email_draft" | "search",
      "needs_approval": boolean,
      "email_to": "optional email",
      "email_subject": "optional subject",
      "search_query": "optional query"
    }
  ]
}`;

  if (openaiKey) {
    try {
      const res = await fetch('https://api.openai.com/v1/chat/completions', {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${openaiKey}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          model: 'gpt-4o-mini',
          response_format: { type: 'json_object' },
          messages: [
            { role: 'system', content: systemPrompt },
            { role: 'user', content: text },
          ],
          temperature: 0.2,
        }),
      });
      if (res.ok) {
        const json = await res.json();
        const parsed = JSON.parse(json.choices?.[0]?.message?.content ?? '{}');
        if (Array.isArray(parsed.tasks) && parsed.tasks.length > 0) {
          return {
            engine: 'openai',
            tasks: parsed.tasks,
            summary: String(parsed.summary ?? `Extracted ${parsed.tasks.length} items.`),
          };
        }
      }
    } catch {
      // fall through
    }
  }

  if (geminiKey) {
    try {
      const res = await fetch(
        `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key=${encodeURIComponent(geminiKey)}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            contents: [{ parts: [{ text: `${systemPrompt}\n\nUser message: ${text}` }] }],
            generationConfig: { responseMimeType: 'application/json', temperature: 0.2 },
          }),
        }
      );
      if (res.ok) {
        const json = await res.json();
        const raw = json.candidates?.[0]?.content?.parts?.[0]?.text ?? '{}';
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed.tasks) && parsed.tasks.length > 0) {
          return {
            engine: 'gemini',
            tasks: parsed.tasks,
            summary: String(parsed.summary ?? `Extracted ${parsed.tasks.length} items.`),
          };
        }
      }
    } catch {
      // fall through
    }
  }

  return deterministicExtract(text);
}
