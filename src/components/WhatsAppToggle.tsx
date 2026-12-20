import { useEffect, useState } from 'react';
import { ArrowUpRight, Bot, MessageCircle, X } from 'lucide-react';
import {
  buildKippsWhatsAppUrl,
  getKippsWaConfig,
  loadKippsWhatsAppWidget,
} from '@/lib/kippsWhatsApp';

export function WhatsAppToggle() {
  const config = getKippsWaConfig();
  const [isOpen, setIsOpen] = useState(false);
  const [message, setMessage] = useState(config.prefillText);

  useEffect(() => loadKippsWhatsAppWidget(), []);

  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setIsOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isOpen]);

  const whatsAppHref = buildKippsWhatsAppUrl(message);

  return (
    <>
      {isOpen && (
        <section
          className="whatsapp-popover"
          id="kipps-whatsapp-popover"
          role="dialog"
          aria-label="Chat with Jarvis on WhatsApp"
        >
          <div className="whatsapp-popover-head">
            <div className="whatsapp-popover-brand">
              <span className="mini-symbol">
                <Bot size={14} />
              </span>
              <div>
                <strong>{config.brand}</strong>
                <span>WhatsApp agent · +{config.phone}</span>
              </div>
            </div>
            <button
              type="button"
              className="whatsapp-popover-close"
              aria-label="Close WhatsApp chat"
              onClick={() => setIsOpen(false)}
            >
              <X size={15} />
            </button>
          </div>
          <p className="whatsapp-popover-tooltip">{config.tooltip}</p>
          <label className="whatsapp-popover-label" htmlFor="kipps-wa-message">
            Message to send
          </label>
          <textarea
            id="kipps-wa-message"
            className="whatsapp-popover-input"
            rows={2}
            value={message}
            onChange={(event) => setMessage(event.target.value)}
          />
          {whatsAppHref && (
            <a
              className="whatsapp-popover-cta"
              href={whatsAppHref}
              target="_blank"
              rel="noreferrer"
            >
              <span>Open WhatsApp chat</span>
              <ArrowUpRight size={15} />
            </a>
          )}
        </section>
      )}
      <button
        type="button"
        className="whatsapp-float"
        aria-expanded={isOpen}
        aria-controls="kipps-whatsapp-popover"
        onClick={() => setIsOpen((open) => !open)}
      >
        <MessageCircle size={19} />
        <span>Chat with Jarvis</span>
      </button>
    </>
  );
}
