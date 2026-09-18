-- Make the two frontend write RPCs SECURITY DEFINER.
--
-- set_csm_score and enqueue_narrative_regen were created SECURITY INVOKER. When
-- migration 000027 revoked INSERT, UPDATE and DELETE on every public table from
-- authenticated, both kept executing as the caller and so both fail at their
-- first write with "permission denied" for every logged-in user. They are the
-- only two authenticated-role RPCs that were not converted; every sibling
-- mutation RPC already runs as definer with its own workspace check inside.
--
-- Bodies below are the live definitions, unchanged except for SECURITY DEFINER.
-- Each already scopes every read and write to current_user_workspace_id(), and
-- search_path is pinned, so the privilege change adds no reach.
--
-- The obvious alternative, re-granting table writes to authenticated, would
-- reopen the PostgREST table endpoints that 000027 closed and bypass the range
-- checks, debounce logic and supersede invariants these bodies enforce.

CREATE OR REPLACE FUNCTION public.set_csm_score(p_account_id uuid, p_score smallint, p_rationale text DEFAULT NULL::text)
 RETURNS uuid
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
DECLARE
    v_workspace_id  uuid        := current_user_workspace_id();
    v_now           timestamptz := now();
    v_dim_id        uuid;
    v_score_id      uuid        := gen_random_uuid();
    v_snapshot_id   uuid        := gen_random_uuid();
    v_overall       smallint;
BEGIN
    IF p_score < 1 OR p_score > 100 THEN
        RAISE EXCEPTION 'score must be between 1 and 100, got %', p_score;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM accounts
        WHERE  id = p_account_id AND workspace_id = v_workspace_id AND deleted_at IS NULL
    ) THEN
        RAISE EXCEPTION 'account not found or access denied: %', p_account_id;
    END IF;

    SELECT id INTO v_dim_id
    FROM   health_dimension_configs
    WHERE  workspace_id = v_workspace_id
      AND  dimension_type = 'csm_score'
      AND  deleted_at IS NULL;

    IF v_dim_id IS NULL THEN
        RAISE EXCEPTION 'csm_score dimension not configured for workspace';
    END IF;

    UPDATE account_dimension_scores
    SET    superseded_at = v_now
    WHERE  account_id   = p_account_id
      AND  dimension_id = v_dim_id
      AND  superseded_at IS NULL;

    INSERT INTO account_dimension_scores (
        id, workspace_id, account_id, dimension_id,
        score, rationale, scored_by, metadata, scored_at
    ) VALUES (
        v_score_id, v_workspace_id, p_account_id, v_dim_id,
        p_score, p_rationale, 'csm', NULL, v_now
    );

    SELECT CASE WHEN SUM(hdc.weight) > 0
               THEN GREATEST(1, LEAST(100,
                        ROUND(SUM(hdc.weight * ads.score) / SUM(hdc.weight))
                    ))::smallint
               ELSE NULL
           END
    INTO   v_overall
    FROM   account_dimension_scores ads
    JOIN   health_dimension_configs  hdc ON hdc.id = ads.dimension_id
    WHERE  ads.account_id     = p_account_id
      AND  ads.superseded_at  IS NULL
      AND  hdc.workspace_id   = v_workspace_id
      AND  hdc.enabled        = true
      AND  hdc.deleted_at     IS NULL;

    UPDATE account_health_snapshots
    SET    superseded_at = v_now
    WHERE  account_id   = p_account_id
      AND  superseded_at IS NULL;

    INSERT INTO account_health_snapshots (
        id, workspace_id, account_id, overall_score,
        dimension_scores, formula_version, computed_at
    )
    SELECT
        v_snapshot_id, v_workspace_id, p_account_id, v_overall,
        jsonb_object_agg(hdc.dimension_type, ads.score),
        'weighted_average_v1', v_now
    FROM   account_dimension_scores ads
    JOIN   health_dimension_configs  hdc ON hdc.id = ads.dimension_id
    WHERE  ads.account_id    = p_account_id
      AND  ads.superseded_at IS NULL
      AND  hdc.workspace_id  = v_workspace_id
      AND  hdc.deleted_at    IS NULL;

    -- Scoped by workspace_id to prevent cross-tenant writes
    UPDATE accounts
    SET    overall_health_score = v_overall
    WHERE  id           = p_account_id
      AND  workspace_id = v_workspace_id;

    INSERT INTO audit_events (
        id, workspace_id, actor_type, actor_id, action,
        resource_type, resource_id, occurred_at, metadata
    ) VALUES (
        gen_random_uuid(), v_workspace_id, 'user', auth.uid()::text, 'csm_score_set',
        'account_dimension_score', v_score_id, v_now,
        jsonb_build_object(
            'account_id', p_account_id,
            'score', p_score,
            'dimension_type', 'csm_score'
        )
    );

    RETURN v_score_id;
END;
$function$

;

CREATE OR REPLACE FUNCTION public.enqueue_narrative_regen(p_account_id uuid)
 RETURNS uuid
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
DECLARE
    v_workspace_id  uuid        := current_user_workspace_id();
    v_now           timestamptz := now();
    v_scheduled_for timestamptz;
    v_last_done     timestamptz;
    v_job_id        uuid;
BEGIN
    -- Verify the account belongs to the caller's workspace.
    IF NOT EXISTS (
        SELECT 1 FROM accounts
        WHERE  id           = p_account_id
          AND  workspace_id = v_workspace_id
          AND  deleted_at   IS NULL
    ) THEN
        RAISE EXCEPTION 'account not found or access denied: %', p_account_id;
    END IF;

    -- 1. Debounce: a pending job is already scheduled in the future.
    IF EXISTS (
        SELECT 1 FROM narrative_regen_jobs
        WHERE  workspace_id   = v_workspace_id
          AND  account_id     = p_account_id
          AND  status         = 'pending'
          AND  scheduled_for  > v_now
    ) THEN
        RETURN NULL;
    END IF;

    -- 2. Rate cap: a DONE job completed within the last 10 minutes.
    SELECT last_updated_at INTO v_last_done
    FROM   narrative_regen_jobs
    WHERE  workspace_id   = v_workspace_id
      AND  account_id     = p_account_id
      AND  status         = 'done'
      AND  last_updated_at > v_now - interval '10 minutes'
    ORDER  BY last_updated_at DESC
    LIMIT  1;

    IF FOUND THEN
        v_scheduled_for := v_last_done + interval '10 minutes';
    ELSE
        v_scheduled_for := v_now + interval '60 seconds';
    END IF;

    -- 3. Insert the job.
    v_job_id := gen_random_uuid();

    INSERT INTO narrative_regen_jobs (
        id, workspace_id, account_id,
        requested_at, scheduled_for,
        status, triggered_by, triggered_by_user_id,
        last_updated_at
    ) VALUES (
        v_job_id, v_workspace_id, p_account_id,
        v_now, v_scheduled_for,
        'pending', 'manual', auth.uid(),
        v_now
    );

    RETURN v_job_id;
END;
$function$

;

-- EXECUTE was granted to PUBLIC at creation and never removed; "REVOKE ... FROM
-- anon" in earlier migrations was a no-op because anon's access flows through
-- PUBLIC. Revoke from PUBLIC and grant to the two roles that call these.
REVOKE EXECUTE ON FUNCTION set_csm_score(uuid, smallint, text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION enqueue_narrative_regen(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION set_csm_score(uuid, smallint, text) TO authenticated, service_role;
GRANT EXECUTE ON FUNCTION enqueue_narrative_regen(uuid) TO authenticated, service_role;
