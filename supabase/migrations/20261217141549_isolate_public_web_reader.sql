SET LOCAL lock_timeout = '800ms';
-- Apply in one transaction as the PostgreSQL schema and role administrator.
-- Provision the login password separately from this SQL.

CREATE ROLE mapilog_web_reader LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS;
ALTER ROLE mapilog_web_reader SET search_path = pg_catalog, public;
ALTER ROLE mapilog_web_reader SET default_transaction_read_only = on;

GRANT USAGE ON SCHEMA public TO mapilog_web_reader;
GRANT mapilog_content_reader TO mapilog_web_reader
    WITH SET TRUE, INHERIT FALSE, ADMIN FALSE;

DO $web_reader$
DECLARE
    table_name text;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'entry_equipment',
        'horse_grade_changes',
        'horse_medical',
        'horse_profile_snapshots',
        'horse_start_training',
        'horse_training',
        'horse_training_rider_observations',
        'horse_weight_history',
        'horses',
        'ingestion_runs',
        'jockey_affiliation_snapshots',
        'jockey_changes',
        'jockeys',
        'model_predictions',
        'odds_snapshots',
        'owner_catalog_snapshots',
        'owners',
        'prediction_model_components',
        'prediction_outcomes',
        'prediction_runs',
        'prediction_settlements',
        'race_articles',
        'race_entries',
        'race_passing_groups',
        'race_results',
        'race_scratches',
        'race_section_results',
        'race_section_times',
        'race_steward_reports',
        'racecourses',
        'races',
        'running_trial_results',
        'running_trials',
        'source_documents',
        'trainer_affiliation_snapshots',
        'trainer_historical_regions',
        'trainer_identity_resolutions',
        'trainer_status_observations',
        'trainers'
    ]
    LOOP
        IF NOT EXISTS (
            SELECT 1
            FROM pg_catalog.pg_class
            WHERE oid = pg_catalog.to_regclass(format('public.%I', table_name))
              AND relrowsecurity
        ) THEN
            RAISE EXCEPTION 'RLS must be enabled on public.%', table_name;
        END IF;
        IF table_name NOT IN ('ingestion_runs', 'source_documents') THEN
            EXECUTE format('GRANT SELECT ON TABLE public.%I TO mapilog_web_reader', table_name);
        END IF;
        EXECUTE format(
            'CREATE POLICY web_reader_select ON public.%I FOR SELECT TO mapilog_web_reader USING (true)',
            table_name
        );
    END LOOP;
END;
$web_reader$;

-- Keep the column and row bounds independent. The restrictive policies also
-- apply if another permissive policy later covers this role through PUBLIC.
GRANT SELECT (id, operation) ON public.source_documents TO mapilog_web_reader;
CREATE POLICY web_reader_source_scope ON public.source_documents
    AS RESTRICTIVE FOR SELECT TO mapilog_web_reader USING (operation = 'dacom23');

GRANT SELECT (id, data_type, status, started_at_ms)
    ON public.ingestion_runs TO mapilog_web_reader;
CREATE POLICY web_reader_ingestion_scope ON public.ingestion_runs
    AS RESTRICTIVE FOR SELECT TO mapilog_web_reader
    USING (data_type = 'owner_catalog_full' AND status = 'completed');
