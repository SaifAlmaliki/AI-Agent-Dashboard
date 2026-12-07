-- Database-level setup, run by a superuser connected to the application database (blyzk),
-- after roles.sql and after the database was created with OWNER blyzk_owner. Safe to run again.
--
--   blyzk_owner  owns the database and the schemas public and twin; runs Alembic
--   twin_app     reads and writes schema twin only (the RCA service)
--   blyzk_app    reads and writes schema public only (the Next.js app, until the API takes over)
--
-- Tables that blyzk_owner creates later get these privileges through the default privileges below.
CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS vector;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO blyzk_owner;
CREATE SCHEMA IF NOT EXISTS twin AUTHORIZATION blyzk_owner;

DO $$
BEGIN
    EXECUTE format('REVOKE CONNECT ON DATABASE %I FROM PUBLIC', current_database());
    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO blyzk_owner, twin_app, blyzk_app', current_database()
    );
END
$$;

GRANT USAGE ON SCHEMA twin TO twin_app;
ALTER DEFAULT PRIVILEGES FOR ROLE blyzk_owner IN SCHEMA twin
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO twin_app;
ALTER DEFAULT PRIVILEGES FOR ROLE blyzk_owner IN SCHEMA twin
    GRANT USAGE, SELECT ON SEQUENCES TO twin_app;

GRANT USAGE ON SCHEMA public TO blyzk_app;
ALTER DEFAULT PRIVILEGES FOR ROLE blyzk_owner IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO blyzk_app;
ALTER DEFAULT PRIVILEGES FOR ROLE blyzk_owner IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO blyzk_app;
