# Project memory

## Product intent & audience

- Product: JARVIS — an AI customer-support agent living on WhatsApp for Kipps AI, resolving "payment failed but money debited" complaints in Indian e-commerce.
- Handles Hindi/English, text and voice notes; verifies transactions against orders; resolves or escalates.
- Escalation hands humans a complete case file (customer statements, checks performed, findings, actions tried, next steps); every step logged and auditable.
- Audience: small/mid Indian D2C brands and marketplaces with low message volume and 1–2 people answering WhatsApp on a phone; not enterprise (already on Zendesk).
- Key value line: "the customer who paid twice and got nothing is the customer you lose forever."
- Delivered: landing page, email login/signup, dark workspace preview (inbox activity, resolution metrics, escalated case files), floating WhatsApp chat CTA wired into signup flow.
- Requirements framing (from user): three capabilities — WhatsApp query resolution, context-aware escalation, smart human handoff with full conversation context; resolve most queries inside WhatsApp, escalate only what truly needs a human.
- Agent workflows must run on the Kipps WhatsApp (Chat) Agent — via API or n8n/Zapier; minimum 3 automated steps; voice is optional bonus.
- Next goal: place the bot in the brand dashboard so the brand's own customers can use the WhatsApp agent (placement TBD).

## Brand personality & voice

- Named persona "JARVIS" — competent, dependable, transparent (anti–black-box positioning).
- Voice suits Hindi/English (Hinglish) customer conversations; warm but efficient.

## Visual design & UX direction

- Framework: Vite + React, Tailwind, JSX, `lucide-react` icons, `@/` path alias (per `.bolt/prompt`).
- Brand: warm orange lead color with four-color gradient accents (user-requested "gradient 4 coloured"); brand guidance referenced from a Figma "Straightforward Brand Guidelines" file.
- High-contrast scheme: bright gradient landing page vs. dark operations/dashboard view.
- Landing page: responsive, animated dashboard preview, feature sections, WhatsApp-focused messaging.
- Floating WhatsApp chat widget pattern (Kipps.ai snippet) — used as an interactive CTA, not dead decoration.

## Decisions, constraints & rationale

- Built as website/web app in Vite + React starter; no extra UI/icon packages installed.
- Auth implemented as working email login/signup; real WhatsApp phone number not yet connected — live messaging pending Kipps phone configuration (keep the Kipps WhatsApp widget config, including its phone field, in secure config when wired).
- Design kept self-contained rather than importing an external design system.
- Fixed a blank-page crash: the Supabase auth client initialized with empty connection values when no environment config exists. Client stays inert until valid configuration is present; app renders normally and sign-in form shows a clear error instead of crashing. Type check, lint, and production build pass.
- Pattern to keep: guard external service clients against missing/empty config so misconfiguration degrades to a visible form error, not a render-time crash.
- Database created (Supabase) with six tables: workspaces, WhatsApp conversations, messages, payment checks, escalated case files, and audit events.
- Multi-tenant security model: rows isolated per authenticated workspace (RLS policies); anonymous access fully revoked; audit events are append-only (update/delete privileges removed from authenticated users).
- Dashboard still uses preview data; next step is wiring it to live database tables.
- Kipps agent integration constraints accepted: all workflows must run through Kipps WhatsApp Agent (API or n8n/Zapier), with ≥3 automated steps per workflow — single-turn bots don't qualify.

## Open questions & assumptions

- Real Kipps WhatsApp support phone number needed to enable live messaging.
- Where in the brand dashboard the WhatsApp agent entry point should live (best placement not yet decided).
- Transaction/order verification logic and escalation flow not yet built; schema exists but no app-side data layer yet.
- Voice note handling not yet implemented (optional per requirements).
- Supabase is wired for auth and database; requires connection settings via environment configuration (keep credentials in secure env config, never in code) before sign-in/data work outside the inert fallback.
- Figma brand guidelines referenced but exact palette tokens beyond the orange + four-color gradient not confirmed.
- Assumed workspace-per-brand tenancy matches future signup flow; needs confirmation once multi-brand onboarding is designed.
- Which integration route (direct API vs. n8n/Zapier) will be used for the Kipps agent is undecided.