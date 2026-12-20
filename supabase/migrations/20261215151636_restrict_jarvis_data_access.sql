REVOKE ALL PRIVILEGES ON TABLE public.workspaces, public.conversations, public.messages, public.payment_checks, public.support_cases, public.audit_events FROM PUBLIC, anon;

GRANT SELECT, INSERT, UPDATE, DELETE ON public.workspaces TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.conversations TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.messages TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.payment_checks TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.support_cases TO authenticated;
GRANT SELECT, INSERT ON public.audit_events TO authenticated;;
