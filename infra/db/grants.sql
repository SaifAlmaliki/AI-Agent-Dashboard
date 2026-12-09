-- Database-level setup, run by a superuser connected to the application database (blyzk),
-- after roles.sql and after the database was created with OWNER blyzk_owner. Safe to run again.
--
--   blyzk_owner  owns the database and the schemas public and twin; runs Alembic
--   blyzk_api    reads and writes both schemas (the one login of every backend program); no DDL,
--                no access to public.alembic_version
--
-- Tables that blyzk_owner creates later get these privileges through the default privileges below.
-- The ALL TABLES / ALL SEQUENCES grants cover tables that exist already (an old volume); the last
-- block retires the logins twin_app and blyzk_app from before blyzk_api.
CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS vector;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO blyzk_owner;
CREATE SCHEMA IF NOT EXISTS twin AUTHORIZATION blyzk_owner;

DO $$
BEGIN
    EXECUTE format('REVOKE CONNECT ON DATABASE %I FROM PUBLIC', current_database());
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO blyzk_owner, blyzk_api', current_database());
END
$$;

GRANT USAGE ON SCHEMA twin, public TO blyzk_api;
ALTER DEFAULT PRIVILEGES FOR ROLE blyzk_owner IN SCHEMA twin, public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO blyzk_api;
ALTER DEFAULT PRIVILEGES FOR ROLE blyzk_owner IN SCHEMA twin, public
    GRANT USAGE, SELECT ON SEQUENCES TO blyzk_api;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA twin, public TO blyzk_api;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA twin, public TO blyzk_api;

DO $$
DECLARE
    r record;
BEGIN
    IF to_regclass('public.alembic_version') IS NOT NULL THEN
        REVOKE ALL ON public.alembic_version FROM blyzk_api;
    END IF;
    IF to_regprocedure('twin.drop_raw_chunks(timestamptz)') IS NOT NULL THEN
        GRANT EXECUTE ON FUNCTION twin.drop_raw_chunks(timestamptz) TO blyzk_api;
    END IF;
    FOR r IN SELECT rolname FROM pg_roles WHERE rolname IN ('twin_app', 'blyzk_app') LOOP
        EXECUTE format('REASSIGN OWNED BY %I TO blyzk_owner', r.rolname);
        EXECUTE format('DROP OWNED BY %I', r.rolname);
        EXECUTE format('DROP ROLE %I', r.rolname);
    END LOOP;
END
$$;
