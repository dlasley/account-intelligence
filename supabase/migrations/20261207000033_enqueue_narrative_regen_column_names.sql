-- enqueue_narrative_regen: use the narrative_regen_jobs column names that exist.
--
-- The table's timestamps are created_at and updated_at (migration 000007). The
-- function body referred to requested_at and last_updated_at, which do not
-- exist, so every call failed with "column does not exist".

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
    -- Verify the account belongs to the caller's workspace. A NULL workspace
    -- (no users row) matches nothing and raises.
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

    -- 2. Rate cap: a DONE job completed within the last 10 minutes. A done
    -- job's updated_at is its completion time.
    SELECT updated_at INTO v_last_done
    FROM   narrative_regen_jobs
    WHERE  workspace_id = v_workspace_id
      AND  account_id   = p_account_id
      AND  status       = 'done'
      AND  updated_at   > v_now - interval '10 minutes'
    ORDER  BY updated_at DESC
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
        created_at, scheduled_for,
        status, triggered_by, triggered_by_user_id,
        updated_at
    ) VALUES (
        v_job_id, v_workspace_id, p_account_id,
        v_now, v_scheduled_for,
        'pending', 'manual', auth.uid(),
        v_now
    );

    RETURN v_job_id;
END;
$function$;

REVOKE EXECUTE ON FUNCTION enqueue_narrative_regen(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION enqueue_narrative_regen(uuid) TO authenticated, service_role;
