SET LOCAL lock_timeout = '5s';

CREATE TABLE mapilog_members.policy_consents (
    account_id uuid REFERENCES mapilog_members.accounts(id) ON DELETE CASCADE,
    terms_version varchar,
    privacy_version varchar,
    age_version varchar,
    accepted_at timestamptz NOT NULL,
    PRIMARY KEY (account_id, terms_version, privacy_version, age_version),
    CHECK (terms_version <> '' AND privacy_version <> '' AND age_version <> '')
);

REVOKE ALL ON TABLE mapilog_members.policy_consents FROM PUBLIC, mapilog_member_app;
DO $$
DECLARE
    api_role text;
BEGIN
    FOR api_role IN
        SELECT rolname FROM pg_catalog.pg_roles
        WHERE rolname IN ('anon', 'authenticated', 'authenticator', 'service_role')
    LOOP
        EXECUTE format('REVOKE ALL ON TABLE mapilog_members.policy_consents FROM %I', api_role);
    END LOOP;
END
$$;

ALTER TABLE mapilog_members.policy_consents ENABLE ROW LEVEL SECURITY;
CREATE POLICY member_app_insert ON mapilog_members.policy_consents
    FOR INSERT TO mapilog_member_app WITH CHECK (true);
GRANT INSERT ON TABLE mapilog_members.policy_consents TO mapilog_member_app;
