import { useMemo, useState } from 'react';
import { PhoneCall, X } from 'lucide-react';

type Props = { userId: string; userName: string; verifiedPhone?: string | null };

const voiceEmbedBase = import.meta.env.VITE_KIPPS_VOICE_CALL_URL as string | undefined;

export function KippsVoiceCall({ userId, userName, verifiedPhone }: Props) {
  const [open, setOpen] = useState(false);
  const callUrl = useMemo(() => {
    if (!voiceEmbedBase || !verifiedPhone) return null;
    try {
      const url = new URL(voiceEmbedBase);
      if (url.protocol !== 'https:') return null;
      url.searchParams.set('caller_id', userId);
      url.searchParams.set('caller_name', userName);
      url.searchParams.set('phone_number', verifiedPhone);
      url.searchParams.set('call_origin', 'jarvis_workspace');
      return url.toString();
    } catch {
      return null;
    }
  }, [userId, userName, verifiedPhone]);

  if (!callUrl) {
    return <p className="voice-unavailable" role="status">
      {voiceEmbedBase ? 'Link and verify your Kipps phone in Settings to start voice calls.' : 'Voice calls need the Kipps web embed URL configured.'}
    </p>;
  }

  return <>
    <button type="button" className="chat-voice-button" onClick={() => setOpen(true)} aria-label="Start Kipps voice conversation" title="Start voice conversation"><PhoneCall size={17} /></button>
    {open && <div className="voice-call-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setOpen(false); }}>
      <section className="voice-call-dialog" role="dialog" aria-modal="true" aria-labelledby="voice-call-title">
        <header><div><h2 id="voice-call-title">Talk with Jarvis</h2><p>Kipps Voice Agent</p></div><button type="button" onClick={() => setOpen(false)} aria-label="End call and close voice panel"><X size={19} /></button></header>
        <p className="voice-call-help">Use the Kipps panel to start the call, allow microphone access, and use its mute or hang-up controls. Closing this panel disconnects the call.</p>
        <iframe key={callUrl} src={callUrl} title="Kipps voice conversation" allow="microphone; autoplay" referrerPolicy="strict-origin-when-cross-origin" />
        <p className="voice-transcript-note">Kipps makes transcripts available after the call ends in its Call History. Live transcript events aren’t exposed by the documented web embed.</p>
      </section>
    </div>}
  </>;
}
