REVOKE UPDATE, DELETE ON TABLE public.audit_events FROM authenticated;
GRANT SELECT, INSERT ON TABLE public.audit_events TO authenticated;;
