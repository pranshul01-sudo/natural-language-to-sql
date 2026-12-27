-- The application's own database, which holds the query history. Safe to run again:
--   docker compose exec postgres psql -U nl2sql_admin -d company_db -f /docker-entrypoint-initdb.d/05_app_database.sql

\getenv app_password APP_DB_PASSWORD

SELECT 'CREATE ROLE nl2sql_app LOGIN CONNECTION LIMIT 20'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'nl2sql_app') \gexec
ALTER ROLE nl2sql_app PASSWORD :'app_password';

SELECT 'CREATE DATABASE nl2sql_app OWNER nl2sql_app'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'nl2sql_app') \gexec

-- Only this role may connect. The role that runs generated SQL cannot see the history, and
-- this role was never allowed into company_db.
REVOKE ALL ON DATABASE nl2sql_app FROM PUBLIC;
