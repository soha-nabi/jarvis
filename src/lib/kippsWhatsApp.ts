import { isValidHttpUrl } from '@/lib/supabase';

export type KippsWaConfig = {
  phone: string;
  brand: string;
  tooltip: string;
  prefillText: string;
};

declare global {
  interface Window {
    kippsWaConfig?: KippsWaConfig;
  }
}

const DEFAULT_KIPPS_SCRIPT_URL = 'https://d3fauc22xtbmpo.cloudfront.net/whatsappagent.js';

export function getKippsWaConfig(): KippsWaConfig {
  return {
    phone: (import.meta.env.VITE_KIPPS_WHATSAPP_PHONE?.trim() || '15559406655').replace(/[^\d]/g, ''),
    brand: import.meta.env.VITE_KIPPS_WHATSAPP_BRAND?.trim() || 'jarvis',
    tooltip:
      import.meta.env.VITE_KIPPS_WHATSAPP_TOOLTIP?.trim() ||
      '👋 Need help? Chat with us on WhatsApp!',
    prefillText:
      import.meta.env.VITE_KIPPS_WHATSAPP_PREFILL?.trim() ||
      'Hi! I have a question about your services.',
  };
}

export function getKippsWidgetScriptUrl(): string {
  const configured = import.meta.env.VITE_KIPPS_WIDGET_SCRIPT_URL?.trim() ?? '';
  return isValidHttpUrl(configured) ? configured : DEFAULT_KIPPS_SCRIPT_URL;
}

export function buildKippsWhatsAppUrl(customMessage?: string): string {
  const explicitUrl = import.meta.env.VITE_KIPPS_WHATSAPP_URL?.trim() ?? '';
  const { phone, prefillText } = getKippsWaConfig();
  const message = (customMessage ?? prefillText).trim();

  if (isValidHttpUrl(explicitUrl)) {
    if (!message) return explicitUrl;
    const url = new URL(explicitUrl);
    if (!url.searchParams.has('text')) {
      url.searchParams.set('text', message);
    }
    return url.toString();
  }

  if (!phone) return '';
  const base = `https://wa.me/${phone}`;
  return message ? `${base}?text=${encodeURIComponent(message)}` : base;
}

export function loadKippsWhatsAppWidget(): () => void {
  const config = getKippsWaConfig();
  const scriptSrc = getKippsWidgetScriptUrl();

  const onLoad = () => {
    window.kippsWaConfig = config;
    if (document.getElementById('kipps-wa-script')) return;

    const script = document.createElement('script');
    script.id = 'kipps-wa-script';
    script.src = scriptSrc;
    script.defer = true;
    script.async = true;
    document.body.appendChild(script);
  };

  if (document.readyState === 'complete') {
    onLoad();
    return () => undefined;
  }

  window.addEventListener('load', onLoad, { once: true });
  return () => window.removeEventListener('load', onLoad);
}
