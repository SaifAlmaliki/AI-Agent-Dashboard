-- Creates the two login roles, or refreshes their passwords when they exist already.
-- Plain SQL, run by a superuser against any database. It reads two session settings,
-- which the caller sets first (infra/db/apply-roles.sh does, and so does the integration-test fixture):
--   SET blyzk.owner_password = '...';   -- blyzk_owner: owns the database, runs Alembic
--   SET blyzk.api_password = '...';     -- blyzk_api:   every backend program (rca-api, workers, Next.js until Task 19)
DO $$
DECLARE
    r record;
BEGIN
    FOR r IN
        SELECT * FROM (VALUES
            ('blyzk_owner', current_setting('blyzk.owner_password')),
            ('blyzk_api', current_setting('blyzk.api_password'))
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
