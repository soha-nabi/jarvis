# Project memory

## Product intent & audience

- Product: JARVIS — an AI customer-support agent living on WhatsApp for Kipps AI, resolving "payment failed but money debited" complaints in Indian e-commerce.
- Handles Hindi/English, text and voice notes; verifies transactions against orders; resolves or escalates.
- Escalation hands humans a complete case file (customer statements, checks performed, findings, actions tried, next steps); every step logged and auditable.
- Audience: small/mid Indian D2C brands and marketplaces with low message volume and 1–2 people answering WhatsApp on a phone; not enterprise (already on Zendesk).
- Key value line: "the customer who paid twice and got nothing is the customer you lose forever."
- Delivered: landing page, email login/signup, dark workspace preview (inbox activity, resolution metrics, escalated case files), floating WhatsApp chat CTA wired into the signup flow.

## Brand personality & voice

- Named persona "JARVIS" — competent, dependable, transparent (anti–black-box positioning).
- Voice should suit Hindi/English (Hinglish) customer conversations; warm but efficient.

## Visual design & UX direction

- Framework: Vite + React, Tailwind, JSX, `lucide-react` icons, `@/` path alias (per `.bolt/prompt`).
- Brand: warm orange lead color with four-color gradient accents (user-requested "gradient 4 coloured"); brand guidance referenced from a Figma "Straightforward Brand Guidelines" file.
- High-contrast scheme: bright gradient landing page vs. dark operations/dashboard view.
- Landing page: responsive, animated dashboard preview, feature sections, WhatsApp-focused messaging.
- Floating WhatsApp chat widget pattern (Kipps.ai snippet) — used as an interactive CTA, not dead decoration.

## Decisions, constraints & rationale

- Built as website/web app in Vite + React starter; no extra UI/icon packages installed.
- Auth implemented as working email login/signup; real WhatsApp phone number not yet connected — live messaging pending Kipps phone configuration (keep the Kipps WhatsApp widget config, including its phone field, in secure config when wired).
- Kept design self-contained rather than importing an external design system (none existed in starter).
- Fixed a blank-page crash: the Supabase auth client was initialized with empty connection values when no environment config exists. The client now stays inert until valid configuration is present; the app renders normally and the sign-in form shows a clear error message instead of crashing. Type check, lint, and production build pass.
- Pattern to keep: guard external service clients against missing/empty config so a misconfigured environment degrades to a visible form error rather than an uncaught render-time crash.

## Open questions & assumptions

- Real Kipps WhatsApp support phone number needed to enable live messaging.
- Actual backend for transaction/order verification and case-file escalation not yet built — workspace is currently a preview.
- Voice note handling (Hindi/English speech input) not yet implemented.
- Assumed demo auth is sufficient for now; production auth/storage approach still undecided. Supabase is wired for auth but requires connection settings via environment configuration (keep credentials in secure env config, never in code) before sign-in works outside the inert fallback.
- Figma brand guidelines referenced but exact palette tokens beyond the orange + four-color gradient not confirmed.