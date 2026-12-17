-- Before serving traffic, run with ON_ERROR_STOP on a fresh connection whose
-- session user is mapilog_web_reader. Checks return no application data.

BEGIN READ ONLY;

DO $verify$
DECLARE
    web_tables constant text[] := ARRAY[
        'entry_equipment', 'horse_grade_changes', 'horse_medical',
        'horse_profile_snapshots', 'horse_start_training', 'horse_training',
        'horse_training_rider_observations', 'horse_weight_history', 'horses',
        'jockey_affiliation_snapshots', 'jockey_changes', 'jockeys',
        'model_predictions', 'odds_snapshots', 'owner_catalog_snapshots', 'owners',
        'prediction_model_components', 'prediction_outcomes', 'prediction_runs',
        'prediction_settlements', 'race_articles', 'race_entries', 'race_passing_groups',
        'race_results', 'race_scratches', 'race_section_results', 'race_section_times',
        'race_steward_reports', 'racecourses', 'races', 'running_trial_results',
        'running_trials', 'trainer_affiliation_snapshots', 'trainer_historical_regions',
        'trainer_identity_resolutions', 'trainer_status_observations', 'trainers'
    ];
    checked_role name;
    table_name text;
    column_name name;
    allowed_columns text[];
    unexpected_object text;
BEGIN
    IF session_user <> 'mapilog_web_reader' OR current_user <> session_user THEN
        RAISE EXCEPTION 'Connect directly as mapilog_web_reader';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_catalog.pg_roles
        WHERE rolname = 'mapilog_web_reader' AND rolcanlogin
          AND NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolinherit
                   OR rolreplication OR rolbypassrls)
    ) OR current_setting('default_transaction_read_only') <> 'on' THEN
        RAISE EXCEPTION 'Unexpected mapilog_web_reader role configuration';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_catalog.pg_auth_members
        WHERE member = 'mapilog_web_reader'::regrole
          AND roleid = 'mapilog_content_reader'::regrole
          AND set_option AND NOT inherit_option AND NOT admin_option
    ) OR EXISTS (
        SELECT 1 FROM pg_catalog.pg_auth_members
        WHERE (member = 'mapilog_web_reader'::regrole
               AND (roleid <> 'mapilog_content_reader'::regrole
                    OR NOT set_option OR inherit_option OR admin_option))
           OR member = 'mapilog_content_reader'::regrole
    ) THEN
        RAISE EXCEPTION 'Unexpected reader role membership';
    END IF;

    FOREACH checked_role IN ARRAY ARRAY['mapilog_web_reader', 'mapilog_content_reader']
    LOOP
        IF has_database_privilege(checked_role, current_database(), 'CREATE') THEN
            RAISE EXCEPTION '% can create schemas', checked_role;
        END IF;

        SELECT n.nspname INTO unexpected_object
        FROM pg_catalog.pg_namespace n
        WHERE has_schema_privilege(checked_role, n.oid, 'CREATE')
           OR (n.nspname IN ('mapilog_members', 'mapilog_feedback')
               AND has_schema_privilege(checked_role, n.oid, 'USAGE'))
        LIMIT 1;
        IF FOUND THEN
            RAISE EXCEPTION '% has unexpected schema access on %', checked_role, unexpected_object;
        END IF;

        -- The planner can reorder WHERE predicates. Guard each kind-specific
        -- ACL lookup with CASE so it only receives supported relations.
        SELECT format('%I.%I', n.nspname, c.relname) INTO unexpected_object
        FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname NOT LIKE 'pg\_%'
          AND n.nspname <> 'information_schema'
          AND has_schema_privilege(checked_role, n.oid, 'USAGE')
          AND CASE WHEN c.relkind IN ('r', 'p', 'v', 'm', 'f') THEN
              has_table_privilege(checked_role, c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
              OR has_any_column_privilege(checked_role, c.oid, 'INSERT, UPDATE, REFERENCES')
              ELSE false
          END
        LIMIT 1;
        IF FOUND THEN
            RAISE EXCEPTION '% has unexpected table privileges on %', checked_role, unexpected_object;
        END IF;

        SELECT format('%I.%I', n.nspname, c.relname) INTO unexpected_object
        FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        WHERE has_schema_privilege(checked_role, n.oid, 'USAGE')
          AND CASE WHEN c.relkind = 'S' THEN
              has_sequence_privilege(checked_role, c.oid, 'USAGE, SELECT, UPDATE')
              ELSE false
          END
        LIMIT 1;
        IF FOUND THEN
            RAISE EXCEPTION '% has unexpected sequence access on %', checked_role, unexpected_object;
        END IF;

        SELECT format('%I.%I', n.nspname, c.relname) INTO unexpected_object
        FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname IN ('public', 'auth', 'storage', 'vault')
          AND has_schema_privilege(checked_role, n.oid, 'USAGE')
          AND CASE WHEN c.relkind IN ('r', 'p', 'v', 'm', 'f') THEN
              has_any_column_privilege(checked_role, c.oid, 'SELECT')
              ELSE false
          END
          AND NOT (
              n.nspname = 'public' AND (
                  checked_role = 'mapilog_web_reader'
                  AND (c.relname = ANY(web_tables) OR c.relname IN ('ingestion_runs', 'source_documents'))
                  OR checked_role = 'mapilog_content_reader'
                  AND c.relname IN ('editorial_heads', 'editorial_revisions')
              )
          )
        LIMIT 1;
        IF FOUND THEN
            RAISE EXCEPTION '% has unexpected read access on %', checked_role, unexpected_object;
        END IF;

        SELECT format('%I.%I', n.nspname, p.proname) INTO unexpected_object
        FROM pg_catalog.pg_proc p
        JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname IN ('public', 'mapilog_members', 'mapilog_feedback')
          AND p.prosecdef
          AND has_schema_privilege(checked_role, n.oid, 'USAGE')
          AND has_function_privilege(checked_role, p.oid, 'EXECUTE')
        LIMIT 1;
        IF FOUND THEN
            RAISE EXCEPTION '% can execute a security-definer routine on %', checked_role, unexpected_object;
        END IF;
    END LOOP;

    FOREACH table_name IN ARRAY web_tables || ARRAY['ingestion_runs', 'source_documents']
    LOOP
        IF NOT row_security_active(format('public.%I', table_name)::regclass) THEN
            RAISE EXCEPTION 'RLS is inactive for %', table_name;
        END IF;
        IF table_name NOT IN ('ingestion_runs', 'source_documents') THEN
            EXECUTE format('SELECT * FROM public.%I LIMIT 0', table_name);
        ELSE
            allowed_columns := CASE table_name
                WHEN 'ingestion_runs' THEN ARRAY['id', 'data_type', 'status', 'started_at_ms']
                ELSE ARRAY['id', 'operation']
            END;
            FOR column_name IN
                SELECT attname FROM pg_catalog.pg_attribute
                WHERE attrelid = format('public.%I', table_name)::regclass
                  AND attnum > 0 AND NOT attisdropped
            LOOP
                IF has_column_privilege(format('public.%I', table_name), column_name, 'SELECT')
                    <> (column_name = ANY(allowed_columns)) THEN
                    RAISE EXCEPTION 'Unexpected effective SELECT privilege for %.%', table_name, column_name;
                END IF;
            END LOOP;
        END IF;
    END LOOP;

    PERFORM id FROM public.ingestion_runs
    WHERE data_type = 'owner_catalog_full' AND status = 'completed'
    ORDER BY started_at_ms DESC, id DESC LIMIT 1;
    PERFORM source.id FROM public.source_documents source
    JOIN public.running_trials trial ON trial.source_document_id = source.id
    WHERE source.operation = 'dacom23' LIMIT 1;
    IF EXISTS (
        SELECT 1 FROM public.ingestion_runs
        WHERE data_type IS DISTINCT FROM 'owner_catalog_full' OR status IS DISTINCT FROM 'completed'
    ) OR EXISTS (
        SELECT 1 FROM public.source_documents WHERE operation IS DISTINCT FROM 'dacom23'
    ) THEN
        RAISE EXCEPTION 'Restricted source or ingestion rows are visible';
    END IF;
END;
$verify$;

SET LOCAL ROLE mapilog_content_reader;
DO $editorial$
BEGIN
    IF current_user <> 'mapilog_content_reader'
       OR NOT row_security_active('public.editorial_heads'::regclass)
       OR NOT row_security_active('public.editorial_revisions'::regclass)
       OR has_column_privilege('public.editorial_heads', 'latest_revision', 'SELECT') THEN
        RAISE EXCEPTION 'Unexpected editorial access configuration';
    END IF;
    PERFORM h.kind, h.slug, r.document FROM public.editorial_heads h
    JOIN public.editorial_revisions r
      ON r.kind = h.kind AND r.slug = h.slug AND r.revision = h.published_revision
    LIMIT 1;
    IF EXISTS (SELECT 1 FROM public.editorial_heads WHERE published_revision IS NULL)
       OR EXISTS (
           SELECT 1 FROM public.editorial_revisions r
           WHERE NOT EXISTS (
               SELECT 1 FROM public.editorial_heads h
               WHERE h.kind = r.kind AND h.slug = r.slug AND h.published_revision = r.revision
           )
       ) THEN
        RAISE EXCEPTION 'Unpublished editorial rows are visible';
    END IF;
END;
$editorial$;

ROLLBACK;
