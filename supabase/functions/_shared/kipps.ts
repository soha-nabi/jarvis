// Official Kipps.AI integration helpers grounded in https://docs.kipps.ai/
// - Credential verification: GET https://backend.kipps.ai/test/ with Authorization: Api-Key <key>
// - Contact create/update & workflow trigger: POST <KIPPS_WORKFLOW_WEBHOOK_URL> with Authorization: Api-Key <key>
//   (Creates or updates contact by matching phone number, maps custom fields, triggers template/voice nodes)

export type KippsContactPayload = {
  phone: string;
  first_name?: string;
  last_name?: string;
  email?: string;
  stage?: string;
  tags?: string[];
  template_name?: 'jarvis_commitment_reminder' | 'jarvis_completion_check' | 'jarvis_daily_agenda';
  channel?: 'whatsapp' | 'voice_fallback';
  [key: string]: unknown;
};

export function normalizePhoneE164(raw: string): string {
  return raw.replace(/[^\d]/g, '');
}

export function getKippsApiKey(): string {
  return (Deno.env.get('KIPPS_API_KEY') ?? '').trim();
}

export function getKippsWebhookUrl(channel: 'whatsapp' | 'voice_fallback' = 'whatsapp'): string {
  if (channel === 'voice_fallback') {
    const voiceUrl = (Deno.env.get('KIPPS_VOICE_WEBHOOK_URL') ?? '').trim();
    if (voiceUrl) return voiceUrl;
  }
  return (Deno.env.get('KIPPS_WORKFLOW_WEBHOOK_URL') ?? '').trim();
}

export async function verifyKippsCredentials(): Promise<{
  ok: boolean;
  configured: boolean;
  status?: number;
  message: string;
}> {
  const apiKey = getKippsApiKey();
  if (!apiKey) {
    return {
      ok: false,
      configured: false,
      message: 'KIPPS_API_KEY is not configured in Supabase Edge Function secrets.',
    };
  }

  const res = await fetch('https://backend.kipps.ai/test/', {
    method: 'GET',
    headers: { Authorization: `Api-Key ${apiKey}` },
  });

  const text = await res.text();
  return {
    ok: res.ok,
    configured: true,
    status: res.status,
    message: text,
  };
}

export async function triggerKippsWorkflow(
  payload: KippsContactPayload,
  channel: 'whatsapp' | 'voice_fallback' = 'whatsapp'
): Promise<{
  ok: boolean;
  configured: boolean;
  status?: number;
  body?: unknown;
  error?: string;
}> {
  const apiKey = getKippsApiKey();
  const webhookUrl = getKippsWebhookUrl(channel);

  if (!apiKey || !webhookUrl) {
    return {
      ok: false,
      configured: false,
      error: !apiKey
        ? 'KIPPS_API_KEY is not configured.'
        : channel === 'voice_fallback'
          ? 'KIPPS_VOICE_WEBHOOK_URL (and KIPPS_WORKFLOW_WEBHOOK_URL) are not configured.'
          : 'KIPPS_WORKFLOW_WEBHOOK_URL is not configured.',
    };
  }

  const cleanPhone = normalizePhoneE164(payload.phone);
  if (!cleanPhone || cleanPhone.length < 8) {
    return { ok: false, configured: true, error: 'A valid phone number (with country code) is required.' };
  }

  const res = await fetch(webhookUrl, {
    method: 'POST',
    headers: {
      Authorization: `Api-Key ${apiKey}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ ...payload, phone: `+${cleanPhone}` }),
  });

  const rawText = await res.text();
  let parsed: unknown = rawText;
  try {
    parsed = JSON.parse(rawText);
  } catch {
    // keep raw text
  }

  if (!res.ok) {
    return {
      ok: false,
      configured: true,
      status: res.status,
      body: parsed,
      error: `Kipps workflow webhook returned HTTP ${res.status}`,
    };
  }

  return { ok: true, configured: true, status: res.status, body: parsed };
}
