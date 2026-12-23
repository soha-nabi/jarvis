# Kipps Voice Agent in JARVIS

JARVIS embeds the official Kipps.AI Voice Agent Web Integration iframe. No Kipps developer API key is placed in browser code.

## Configure the embed

1. In Kipps.AI, open **Voice Agents**, select the active JARVIS agent, and open **Embed ? Web Integration**.
2. Keep **Start call automatically** off. Copy the iframe `src` URL and use its origin and `/iframe-voice-bot/<agent-id>/call` path as `VITE_KIPPS_VOICE_CALL_URL` in the frontend `.env`. Remove the sample query string; JARVIS supplies per-user parameters.
3. Ensure the Voice Agent has working AI and Speech Settings (language, STT/TTS or a Realtime model) and that the organization has call credits. Save and test it from Kipps **Test Agent ? Web Call** first.
4. Set the frontend environment variable, restart Vite locally or rebuild/redeploy the frontend. The deployed JARVIS site must use HTTPS for browser microphone access.
5. Sign into JARVIS, open **Settings**, generate the WhatsApp link code, then send `LINK <code>` from the phone and wait for verified status. The voice embed only launches when this verified phone is available.
6. In JARVIS chat, press the phone icon. Allow microphone access in the Kipps call frame. Mute/unmute and end the call using the controls inside Kipps. Closing the JARVIS voice panel removes the frame and ends its call.

The app passes the authenticated Supabase user ID as `caller_id`, the authenticated display name as `caller_name`, and the already verified phone as `phone_number`. Kipps documents these as its web-call tracking fields. The phone is transmitted to Kipps and may be used to resolve/create its Contact record; configure the agent and Kipps account accordingly.

## Transcript and state limits

The documented iframe has its own microphone permission prompt, call/mute/hang-up controls, and animated call UI. It does not document a parent-page API or live transcript events. Kipps documents transcript delivery in a Speech Settings webhook **after the call ends**. JARVIS does not currently ingest that post-call payload into authenticated chat history, so voice transcripts remain available from Kipps Call History and are not shown as live JARVIS messages.

`VITE_KIPPS_VOICE_CALL_URL` is a public embed address, not a credential. Never place `KIPPS_API_KEY`, `KIPPS_WEBHOOK_SECRET`, or other private keys in `VITE_*` variables.
