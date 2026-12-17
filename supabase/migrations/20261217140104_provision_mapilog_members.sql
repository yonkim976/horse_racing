-- Provision once as the PostgreSQL schema owner. Use a fresh login dedicated
-- to member requests, then set its password separately with psql \password.
-- Keep mapilog_members outside the Supabase Data API exposed schemas and add
-- no tables from this schema to Realtime publications. Use this login only in
-- the member server's dedicated connection pool. Review permissions granted
-- to PUBLIC in the target database when verifying account isolation.

-- Run as postgres in a single migration transaction (PostgreSQL 16+).
SET LOCAL lock_timeout = '5s';
CREATE ROLE mapilog_member_app LOGIN NOINHERIT;
ALTER ROLE mapilog_member_app SET search_path = pg_catalog;
CREATE SCHEMA mapilog_members;

CREATE TABLE mapilog_members.accounts (
    id uuid PRIMARY KEY,
    subject_hash varchar(64) NOT NULL UNIQUE CHECK (subject_hash ~ '^[0-9a-f]{64}$'),
    active boolean NOT NULL,
    created_at timestamptz NOT NULL
);

CREATE TABLE mapilog_members.sessions (
    session_hash varchar(64) PRIMARY KEY CHECK (session_hash ~ '^[0-9a-f]{64}$'),
    account_id uuid NOT NULL REFERENCES mapilog_members.accounts(id) ON DELETE CASCADE,
    signed_in_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL CHECK (expires_at > signed_in_at),
    signup_pending boolean NOT NULL
);
CREATE INDEX sessions_account_id_idx ON mapilog_members.sessions (account_id);
CREATE INDEX sessions_expires_at_idx ON mapilog_members.sessions (expires_at);

CREATE TABLE mapilog_members.login_flows (
    state_hash varchar(64) PRIMARY KEY CHECK (state_hash ~ '^[0-9a-f]{64}$'),
    browser_hash varchar(64) NOT NULL CHECK (browser_hash ~ '^[0-9a-f]{64}$'),
    slug varchar(128) NOT NULL CHECK (slug ~ '^[a-z0-9-]*$'),
    expires_at timestamptz NOT NULL
);
CREATE INDEX login_flows_expires_at_idx ON mapilog_members.login_flows (expires_at);

REVOKE ALL ON SCHEMA mapilog_members FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA mapilog_members FROM PUBLIC;
DO $$
DECLARE
    api_role text;
BEGIN
    FOR api_role IN
        SELECT rolname FROM pg_catalog.pg_roles
        WHERE rolname IN ('anon', 'authenticated', 'authenticator', 'service_role')
    LOOP
        EXECUTE format('REVOKE ALL ON SCHEMA mapilog_members FROM %I', api_role);
        EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA mapilog_members FROM %I', api_role);
    END LOOP;
END
$$;

ALTER TABLE mapilog_members.accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE mapilog_members.sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE mapilog_members.login_flows ENABLE ROW LEVEL SECURITY;

CREATE POLICY member_app_access ON mapilog_members.accounts
    TO mapilog_member_app USING (true) WITH CHECK (true);
CREATE POLICY member_app_access ON mapilog_members.sessions
    TO mapilog_member_app USING (true) WITH CHECK (true);
CREATE POLICY member_app_access ON mapilog_members.login_flows
    TO mapilog_member_app USING (true) WITH CHECK (true);

GRANT USAGE ON SCHEMA mapilog_members TO mapilog_member_app;
GRANT SELECT, INSERT, DELETE
    ON mapilog_members.accounts, mapilog_members.sessions, mapilog_members.login_flows
    TO mapilog_member_app;
GRANT UPDATE (signup_pending) ON mapilog_members.sessions TO mapilog_member_app;

-- Execute as the scheduling database owner. No public RPC or web endpoint.
SELECT cron.schedule('mapilog-member-expiry', '17 * * * *', $prune$
    DELETE FROM mapilog_members.login_flows WHERE expires_at <= now();
    DELETE FROM mapilog_members.sessions WHERE expires_at <= now();
$prune$);

-- The managed postgres login holds pg_read_all_data and must not be used
-- by the public web app when membership opens.
DO $checks$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_roles r CROSS JOIN pg_class c
        WHERE c.relnamespace = 'mapilog_members'::regnamespace AND c.relkind = 'r'
          AND (r.rolname IN ('anon','authenticated','service_role','authenticator')
               OR (r.rolname LIKE 'mapilog_%' AND r.rolname <> 'mapilog_member_app'))
          AND (has_any_column_privilege(r.oid, c.oid, 'SELECT,INSERT,UPDATE,REFERENCES')
               OR has_table_privilege(r.oid,c.oid,'DELETE,TRUNCATE,TRIGGER'))
    ) THEN
        RAISE EXCEPTION 'Unexpected access to member data';
    END IF;
END
$checks$;
