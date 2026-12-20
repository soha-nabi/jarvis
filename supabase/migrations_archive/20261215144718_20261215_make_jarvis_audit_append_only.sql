/*
# Make audit history append-only

1. Security Changes
- Removes UPDATE and DELETE privileges from the authenticated browser role on audit_events.
- Keeps SELECT and INSERT for workspace owners, with row policies still enforced.

2. Important Notes
- Audit history cannot be changed or removed through the client.
- No records or columns are removed.
*/

REVOKE UPDATE, DELETE ON TABLE public.audit_events FROM authenticated;
GRANT SELECT, INSERT ON TABLE public.audit_events TO authenticated;
