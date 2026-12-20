/*
# Restrict Jarvis data to signed-in owners

1. Security Changes
- Removes inherited public and anon table privileges from every Jarvis table.
- Restores only the authenticated privileges required by the owner-scoped policies.
- Keeps audit events append-only from the browser.

2. Important Notes
- Anonymous browser requests cannot read, create, change, or delete workspace data.
- Existing row level security policies remain the source of record for ownership checks.
- No tables, columns, or user data are removed.
*/

REVOKE ALL PRIVILEGES ON TABLE public.workspaces, public.conversations, public.messages, public.payment_checks, public.support_cases, public.audit_events FROM PUBLIC, anon;

GRANT SELECT, INSERT, UPDATE, DELETE ON public.workspaces TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.conversations TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.messages TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.payment_checks TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.support_cases TO authenticated;
GRANT SELECT, INSERT ON public.audit_events TO authenticated;
