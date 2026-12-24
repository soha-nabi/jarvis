import { useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { Mic, X } from 'lucide-react';

type Props = { userId: string; userName: string; verifiedPhone?: string | null };

const voiceEmbedBase = import.meta.env.VITE_KIPPS_VOICE_CALL_URL as string | undefined;

export function KippsVoiceCall({ userId, userName, verifiedPhone }: Props) {
  const [open, setOpen] = useState(false);
  const callUrl = useMemo(() => {
    if (!voiceEmbedBase || !userId) return null;
    try {
      const url = new URL(voiceEmbedBase);
      if (url.protocol !== 'https:') return null;
      // Never inherit a sample phone or caller identity from the embed snippet.
      url.search = '';
      url.hash = '';
      url.searchParams.set('caller_id', userId);
      url.searchParams.set('caller_name', userName);
      if (verifiedPhone) url.searchParams.set('phone_number', verifiedPhone);
      url.searchParams.set('call_origin', 'jarvis_workspace');
      return url.toString();
    } catch {
      return null;
    }
  }, [userId, userName, verifiedPhone]);

  const label = callUrl ? 'Start voice conversation' : 'Voice unavailable. Check the Kipps embed URL.';
  return <>
    <button
      type="button"
      className="chat-voice-button"
      disabled={!callUrl}
      onClick={() => setOpen(true)}
      aria-label={label}
      title={label}
      aria-haspopup="dialog"
    >
      <Mic size={18} aria-hidden="true" />
    </button>
    {open && callUrl && createPortal(
      <dialog
        ref={(panel) => { if (panel && !panel.open) panel.showModal(); }}
        className="voice-call-dialog"
        aria-labelledby="voice-call-title"
        onClose={() => setOpen(false)}
        onClick={(event) => {
          if (event.target !== event.currentTarget) return;
          const rect = event.currentTarget.getBoundingClientRect();
          if (event.clientX < rect.left || event.clientX > rect.right ||
              event.clientY < rect.top || event.clientY > rect.bottom) {
            event.currentTarget.close();
          }
        }}
      >
        <header>
          <div><h2 id="voice-call-title">Talk with Jarvis</h2><p>Kipps Voice Agent</p></div>
          <button type="button" onClick={() => setOpen(false)} aria-label="End call and close voice panel"><X size={19} /></button>
        </header>
        <p className="voice-call-help">Start the call below and allow microphone access. Closing this panel ends the call.</p>
        <iframe key={callUrl} src={callUrl} title="Kipps voice conversation" allow="microphone; autoplay" referrerPolicy="strict-origin-when-cross-origin" />
      </dialog>,
      document.body,
    )}
  </>;
}
