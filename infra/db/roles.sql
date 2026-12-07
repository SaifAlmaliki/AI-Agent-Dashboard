-- Creates the three login roles, or refreshes their passwords when they exist already.
-- Plain SQL, run by a superuser against any database. It reads three session settings,
-- which the caller sets first (infra/db/10-init.sh does, and so does the integration-test fixture):
--   SET blyzk.owner_password = '...';      -- blyzk_owner: owns the database, runs Alembic
--   SET blyzk.twin_app_password = '...';   -- twin_app:    the RCA service (schema twin)
--   SET blyzk.blyzk_app_password = '...';  -- blyzk_app:   the Next.js app (schema public), interim
DO $$
DECLARE
    r record;
BEGIN
    FOR r IN
        SELECT * FROM (VALUES
            ('blyzk_owner', current_setting('blyzk.owner_password')),
            ('twin_app', current_setting('blyzk.twin_app_password')),
            ('blyzk_app', current_setting('blyzk.blyzk_app_password'))
        ) AS t(name, password)
    LOOP
        IF EXISTS (SELECT FROM pg_roles WHERE rolname = r.name) THEN
            EXECUTE format('ALTER ROLE %I LOGIN NOSUPERUSER PASSWORD %L', r.name, r.password);
        ELSE
            EXECUTE format('CREATE ROLE %I LOGIN PASSWORD %L', r.name, r.password);
        END IF;
    END LOOP;
END
$$;
