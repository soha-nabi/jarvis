CREATE INDEX IF NOT EXISTS workspaces_owner_id_idx ON public.workspaces (owner_id);
CREATE INDEX IF NOT EXISTS messages_workspace_id_idx ON public.messages (workspace_id);
CREATE INDEX IF NOT EXISTS payment_checks_workspace_id_idx ON public.payment_checks (workspace_id);
CREATE INDEX IF NOT EXISTS support_cases_conversation_id_idx ON public.support_cases (conversation_id);
CREATE INDEX IF NOT EXISTS audit_events_conversation_id_idx ON public.audit_events (conversation_id);
CREATE INDEX IF NOT EXISTS audit_events_case_id_idx ON public.audit_events (case_id);

DROP POLICY IF EXISTS "Owners can view workspaces" ON public.workspaces;
CREATE POLICY "Owners can view workspaces" ON public.workspaces FOR SELECT TO authenticated USING ((select auth.uid()) = owner_id);
DROP POLICY IF EXISTS "Users can create own workspaces" ON public.workspaces;
CREATE POLICY "Users can create own workspaces" ON public.workspaces FOR INSERT TO authenticated WITH CHECK ((select auth.uid()) = owner_id);
DROP POLICY IF EXISTS "Owners can update workspaces" ON public.workspaces;
CREATE POLICY "Owners can update workspaces" ON public.workspaces FOR UPDATE TO authenticated USING ((select auth.uid()) = owner_id) WITH CHECK ((select auth.uid()) = owner_id);
DROP POLICY IF EXISTS "Owners can delete workspaces" ON public.workspaces;
CREATE POLICY "Owners can delete workspaces" ON public.workspaces FOR DELETE TO authenticated USING ((select auth.uid()) = owner_id);

DROP POLICY IF EXISTS "Owners can view conversations" ON public.conversations;
CREATE POLICY "Owners can view conversations" ON public.conversations FOR SELECT TO authenticated USING (EXISTS (SELECT 1 FROM public.workspaces w WHERE w.id = conversations.workspace_id AND w.owner_id = (select auth.uid())));
DROP POLICY IF EXISTS "Owners can create conversations" ON public.conversations;
CREATE POLICY "Owners can create conversations" ON public.conversations FOR INSERT TO authenticated WITH CHECK (EXISTS (SELECT 1 FROM public.workspaces w WHERE w.id = conversations.workspace_id AND w.owner_id = (select auth.uid())));
DROP POLICY IF EXISTS "Owners can update conversations" ON public.conversations;
CREATE POLICY "Owners can update conversations" ON public.conversations FOR UPDATE TO authenticated USING (EXISTS (SELECT 1 FROM public.workspaces w WHERE w.id = conversations.workspace_id AND w.owner_id = (select auth.uid()))) WITH CHECK (EXISTS (SELECT 1 FROM public.workspaces w WHERE w.id = conversations.workspace_id AND w.owner_id = (select auth.uid())));
DROP POLICY IF EXISTS "Owners can delete conversations" ON public.conversations;
CREATE POLICY "Owners can delete conversations" ON public.conversations FOR DELETE TO authenticated USING (EXISTS (SELECT 1 FROM public.workspaces w WHERE w.id = conversations.workspace_id AND w.owner_id = (select auth.uid())));

DROP POLICY IF EXISTS "Owners can view messages" ON public.messages;
CREATE POLICY "Owners can view messages" ON public.messages FOR SELECT TO authenticated USING (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = messages.conversation_id AND c.workspace_id = messages.workspace_id AND w.owner_id = (select auth.uid())));
DROP POLICY IF EXISTS "Owners can create messages" ON public.messages;
CREATE POLICY "Owners can create messages" ON public.messages FOR INSERT TO authenticated WITH CHECK (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = messages.conversation_id AND c.workspace_id = messages.workspace_id AND w.owner_id = (select auth.uid())));
DROP POLICY IF EXISTS "Owners can update messages" ON public.messages;
CREATE POLICY "Owners can update messages" ON public.messages FOR UPDATE TO authenticated USING (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = messages.conversation_id AND c.workspace_id = messages.workspace_id AND w.owner_id = (select auth.uid()))) WITH CHECK (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = messages.conversation_id AND c.workspace_id = messages.workspace_id AND w.owner_id = (select auth.uid())));
DROP POLICY IF EXISTS "Owners can delete messages" ON public.messages;
CREATE POLICY "Owners can delete messages" ON public.messages FOR DELETE TO authenticated USING (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = messages.conversation_id AND c.workspace_id = messages.workspace_id AND w.owner_id = (select auth.uid())));

DROP POLICY IF EXISTS "Owners can view payment checks" ON public.payment_checks;
CREATE POLICY "Owners can view payment checks" ON public.payment_checks FOR SELECT TO authenticated USING (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = payment_checks.conversation_id AND c.workspace_id = payment_checks.workspace_id AND w.owner_id = (select auth.uid())));
DROP POLICY IF EXISTS "Owners can create payment checks" ON public.payment_checks;
CREATE POLICY "Owners can create payment checks" ON public.payment_checks FOR INSERT TO authenticated WITH CHECK (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = payment_checks.conversation_id AND c.workspace_id = payment_checks.workspace_id AND w.owner_id = (select auth.uid())));
DROP POLICY IF EXISTS "Owners can update payment checks" ON public.payment_checks;
CREATE POLICY "Owners can update payment checks" ON public.payment_checks FOR UPDATE TO authenticated USING (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = payment_checks.conversation_id AND c.workspace_id = payment_checks.workspace_id AND w.owner_id = (select auth.uid()))) WITH CHECK (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = payment_checks.conversation_id AND c.workspace_id = payment_checks.workspace_id AND w.owner_id = (select auth.uid())));
DROP POLICY IF EXISTS "Owners can delete payment checks" ON public.payment_checks;
CREATE POLICY "Owners can delete payment checks" ON public.payment_checks FOR DELETE TO authenticated USING (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = payment_checks.conversation_id AND c.workspace_id = payment_checks.workspace_id AND w.owner_id = (select auth.uid())));

DROP POLICY IF EXISTS "Owners can view support cases" ON public.support_cases;
CREATE POLICY "Owners can view support cases" ON public.support_cases FOR SELECT TO authenticated USING (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = support_cases.conversation_id AND c.workspace_id = support_cases.workspace_id AND w.owner_id = (select auth.uid())));
DROP POLICY IF EXISTS "Owners can create support cases" ON public.support_cases;
CREATE POLICY "Owners can create support cases" ON public.support_cases FOR INSERT TO authenticated WITH CHECK (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = support_cases.conversation_id AND c.workspace_id = support_cases.workspace_id AND w.owner_id = (select auth.uid())));
DROP POLICY IF EXISTS "Owners can update support cases" ON public.support_cases;
CREATE POLICY "Owners can update support cases" ON public.support_cases FOR UPDATE TO authenticated USING (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = support_cases.conversation_id AND c.workspace_id = support_cases.workspace_id AND w.owner_id = (select auth.uid()))) WITH CHECK (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = support_cases.conversation_id AND c.workspace_id = support_cases.workspace_id AND w.owner_id = (select auth.uid())));
DROP POLICY IF EXISTS "Owners can delete support cases" ON public.support_cases;
CREATE POLICY "Owners can delete support cases" ON public.support_cases FOR DELETE TO authenticated USING (EXISTS (SELECT 1 FROM public.conversations c JOIN public.workspaces w ON w.id = c.workspace_id WHERE c.id = support_cases.conversation_id AND c.workspace_id = support_cases.workspace_id AND w.owner_id = (select auth.uid())));

DROP POLICY IF EXISTS "Owners can view audit events" ON public.audit_events;
CREATE POLICY "Owners can view audit events" ON public.audit_events FOR SELECT TO authenticated USING (EXISTS (SELECT 1 FROM public.workspaces w WHERE w.id = audit_events.workspace_id AND w.owner_id = (select auth.uid())));
DROP POLICY IF EXISTS "Owners can create audit events" ON public.audit_events;
CREATE POLICY "Owners can create audit events" ON public.audit_events FOR INSERT TO authenticated WITH CHECK (EXISTS (SELECT 1 FROM public.workspaces w WHERE w.id = audit_events.workspace_id AND w.owner_id = (select auth.uid())));

