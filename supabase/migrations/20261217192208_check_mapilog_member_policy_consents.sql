SET LOCAL lock_timeout = '5s';

-- The OIDC server uses its dedicated database role after verifying the Google identity.
-- Keep this function in the private member schema and keep table access INSERT-only.
CREATE FUNCTION mapilog_members.has_policy_consent(
    requested_account_id uuid,
    requested_terms_version text,
    requested_privacy_version text,
    requested_age_version text
) RETURNS boolean
LANGUAGE sql STABLE STRICT SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM mapilog_members.policy_consents AS consent
        WHERE consent.account_id = requested_account_id
          AND consent.terms_version = requested_terms_version
          AND consent.privacy_version = requested_privacy_version
          AND consent.age_version = requested_age_version
    )
$$;

REVOKE ALL ON FUNCTION mapilog_members.has_policy_consent(uuid, text, text, text)
    FROM PUBLIC;
DO $$
DECLARE
    excluded_role text;
BEGIN
    FOR excluded_role IN
        SELECT rolname FROM pg_catalog.pg_roles
        WHERE rolname IN ('anon', 'authenticated', 'authenticator', 'service_role')
           OR (pg_catalog.starts_with(rolname::text, 'mapilog_')
               AND rolname <> 'mapilog_member_app')
    LOOP
        EXECUTE format(
            'REVOKE ALL ON FUNCTION mapilog_members.has_policy_consent(uuid, text, text, text) FROM %I',
            excluded_role
        );
    END LOOP;
END
$$;

GRANT EXECUTE ON FUNCTION mapilog_members.has_policy_consent(uuid, text, text, text)
    TO mapilog_member_app;
