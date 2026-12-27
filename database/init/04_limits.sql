-- Resource limits for the application's role. Safe to run again on an existing database:
--   docker compose exec postgres psql -U nl2sql_admin -d company_db -f /docker-entrypoint-initdb.d/04_limits.sql

-- Backstops. The application sets its own, shorter statement timeout when it connects.
ALTER ROLE nl2sql_reader SET statement_timeout = '30s';
ALTER ROLE nl2sql_reader SET lock_timeout = '2s';
ALTER ROLE nl2sql_reader SET idle_in_transaction_session_timeout = '60s';

-- Stops a huge sort or join from filling the disk. Only an administrator can change this
-- setting, so unlike the timeouts above, a session cannot raise it for itself.
ALTER ROLE nl2sql_reader SET temp_file_limit = '256MB';

-- PostgreSQL lets every role store large objects, hold advisory locks and stop its own
-- sessions. Generated queries need none of these, so only administrators keep them.
DO $$
DECLARE
    name regprocedure;
BEGIN
    FOR name IN
        SELECT oid::regprocedure FROM pg_proc
        WHERE pronamespace = 'pg_catalog'::regnamespace
          AND proname ~ '^(lo_|lowrite$|pg_(try_)?advisory_|pg_(cancel|terminate)_backend$)'
    LOOP
        EXECUTE format('REVOKE EXECUTE ON FUNCTION %s FROM PUBLIC', name);
    END LOOP;
END $$;
