-- Make two implicit protections explicit. Neither changes behaviour today;
-- both remove a reliance on a default that a future reader would have to know.
--
-- Found by an introspection pass against the live database, not by reading
-- migrations. See .private/architect/2026-08-27-live-schema-audit.md.

-- 1. WITH CHECK on every workspace-isolation policy.
--
-- These are FOR ALL policies carrying only USING. Postgres applies the USING
-- expression as the row check when WITH CHECK is omitted, so the write path is
-- already constrained to the caller's workspace and this is not a fix for a
-- live hole. It is stated explicitly because the repo convention is that every
-- workspace-isolation policy carries both, and because a later edit that
-- narrows USING for visibility reasons would silently narrow the write check
-- with it.
ALTER POLICY workspace_isolation ON account_dimension_scores
    USING (workspace_id = current_user_workspace_id())
    WITH CHECK (workspace_id = current_user_workspace_id());
ALTER POLICY workspace_isolation ON account_health_snapshots
    USING (workspace_id = current_user_workspace_id())
    WITH CHECK (workspace_id = current_user_workspace_id());
ALTER POLICY workspace_isolation ON accounts
    USING (workspace_id = current_user_workspace_id())
    WITH CHECK (workspace_id = current_user_workspace_id());
ALTER POLICY workspace_isolation ON api_keys
    USING (workspace_id = current_user_workspace_id())
    WITH CHECK (workspace_id = current_user_workspace_id());
ALTER POLICY workspace_isolation ON audit_events
    USING (workspace_id = current_user_workspace_id())
    WITH CHECK (workspace_id = current_user_workspace_id());
ALTER POLICY workspace_isolation ON contacts
    USING (workspace_id = current_user_workspace_id())
    WITH CHECK (workspace_id = current_user_workspace_id());
ALTER POLICY workspace_isolation ON health_dimension_configs
    USING (workspace_id = current_user_workspace_id())
    WITH CHECK (workspace_id = current_user_workspace_id());
ALTER POLICY workspace_isolation ON narrative_regen_jobs
    USING (workspace_id = current_user_workspace_id())
    WITH CHECK (workspace_id = current_user_workspace_id());
ALTER POLICY workspace_isolation ON narratives
    USING (workspace_id = current_user_workspace_id())
    WITH CHECK (workspace_id = current_user_workspace_id());
ALTER POLICY outreach_drafts_workspace_isolation ON outreach_drafts
    USING (workspace_id = current_user_workspace_id())
    WITH CHECK (workspace_id = current_user_workspace_id());
ALTER POLICY workspace_isolation ON raw_inbound_events
    USING (workspace_id = current_user_workspace_id())
    WITH CHECK (workspace_id = current_user_workspace_id());
ALTER POLICY workspace_isolation ON service_accounts
    USING (workspace_id = current_user_workspace_id())
    WITH CHECK (workspace_id = current_user_workspace_id());
ALTER POLICY workspace_isolation ON signals
    USING (workspace_id = current_user_workspace_id())
    WITH CHECK (workspace_id = current_user_workspace_id());
ALTER POLICY workspace_isolation ON users
    USING (workspace_id = current_user_workspace_id())
    WITH CHECK (workspace_id = current_user_workspace_id());

-- 2. Remove the default PUBLIC EXECUTE from every application RPC.
--
-- Postgres grants EXECUTE on a new function to PUBLIC, and every role, anon
-- included, is a member of PUBLIC. "REVOKE EXECUTE ... FROM anon" only removes
-- a grant made directly to anon, so the revokes in migrations 000002, 000006 and
-- 000027 changed nothing: has_function_privilege('anon', ...) was true for
-- all of them. Revoking from PUBLIC is what removes anon, so the callers that
-- need access are granted by name. Each body already refuses an anon caller
-- (the super-user gates COALESCE their subquery to false; the workspace checks
-- compare against a NULL current_user_workspace_id()), so this is defence in
-- depth behind gates that hold today.
--
-- Deliberately NOT revoked: current_user_workspace_id(). It is called by 21 RLS
-- policies, and policy expressions execute with the caller's privileges, so
-- removing anon's access would make those policies raise a permission error
-- instead of returning no rows. get_account_list() is left as-is for the same
-- reason of caution; it is SECURITY INVOKER and self-scopes.
REVOKE EXECUTE ON FUNCTION am_i_super_user() FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION list_all_workspaces_with_metadata() FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION get_account_detail_for_workspace(text, text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION list_accounts_for_workspace(text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION activate_candidate_account(uuid) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION dismiss_candidate_account(uuid) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION update_outreach_draft(uuid, text, text, text, text, uuid) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION am_i_super_user() TO authenticated, service_role;
GRANT EXECUTE ON FUNCTION list_all_workspaces_with_metadata() TO authenticated, service_role;
GRANT EXECUTE ON FUNCTION get_account_detail_for_workspace(text, text) TO authenticated, service_role;
GRANT EXECUTE ON FUNCTION list_accounts_for_workspace(text) TO authenticated, service_role;
GRANT EXECUTE ON FUNCTION activate_candidate_account(uuid) TO authenticated, service_role;
GRANT EXECUTE ON FUNCTION dismiss_candidate_account(uuid) TO authenticated, service_role;
GRANT EXECUTE ON FUNCTION update_outreach_draft(uuid, text, text, text, text, uuid) TO authenticated, service_role;
