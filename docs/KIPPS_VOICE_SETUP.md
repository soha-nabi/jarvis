# Kipps Voice Agent in JARVIS

JARVIS embeds the official Kipps.AI Voice Agent Web Integration iframe. No Kipps developer API key is placed in browser code.

## Configure the embed

1. In Kipps.AI, open **Voice Agents**, select the active JARVIS agent, and open **Embed → Web Integration**.
2. Keep **Start call automatically** off. Copy the iframe `src` URL and use its origin and `/iframe-voice-bot/<agent-id>/call` path as `VITE_KIPPS_VOICE_CALL_URL` in the frontend `.env`. Remove the sample query string; JARVIS supplies per-user parameters.
3. Ensure the Voice Agent has working AI and Speech Settings (language, STT/TTS or a Realtime model) and that the organization has call credits. Save and test it from Kipps **Test Agent → Web Call** first.
4. Set the frontend environment variable, restart Vite locally or rebuild/redeploy the frontend. The deployed JARVIS site must use HTTPS for browser microphone access.
5. Sign in to JARVIS and select the microphone beside Send. Allow microphone access and start the web call in the Kipps panel. Close the panel or press Escape to disconnect.
6. Test with an unlinked account first. The iframe should receive the signed-in user's ID and display name without a phone number. A verified WhatsApp link adds the verified number, which Kipps may use to match or create a contact.

Browser calls use the [Kipps web embed](https://docs.kipps.ai/voice-agent/embed/web). Caller parameters are for display and tracking only. They do not authorize personal actions or verify WhatsApp ownership. WhatsApp linking remains separate under Settings.

## Transcript and state limits

The documented iframe has its own microphone permission prompt, call/mute/hang-up controls, and animated call UI. It does not document a parent-page API or live transcript events. Kipps documents transcript delivery in a Speech Settings webhook **after the call ends**. JARVIS does not currently ingest that post-call payload into authenticated chat history, so voice transcripts remain available from Kipps Call History and are not shown as live JARVIS messages.

`VITE_KIPPS_VOICE_CALL_URL` is a public embed address, not a credential. Never place `KIPPS_API_KEY`, `KIPPS_WEBHOOK_SECRET`, or other private keys in `VITE_*` variables.
