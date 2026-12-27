-- Least-privilege roles. Passwords come from the container's environment, so no
-- secret is stored in this file.

\getenv reader_password TARGET_DB_PASSWORD
\getenv test_password TEST_DB_PASSWORD

-- By default every role may connect to every database. Turn that off.
REVOKE ALL ON DATABASE company_db, postgres, template1 FROM PUBLIC;

-- The application's role: it can read the sample tables and nothing else.
CREATE ROLE nl2sql_reader LOGIN PASSWORD :'reader_password' CONNECTION LIMIT 20;
ALTER ROLE nl2sql_reader SET default_transaction_read_only = on;
GRANT CONNECT ON DATABASE company_db TO nl2sql_reader;
GRANT USAGE ON SCHEMA public TO nl2sql_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO nl2sql_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO nl2sql_reader;

-- Integration tests create and drop tables, so they get their own database and a
-- role that has no access to company_db.
CREATE ROLE nl2sql_test LOGIN PASSWORD :'test_password' CONNECTION LIMIT 20;
CREATE DATABASE company_test_db OWNER nl2sql_test;
REVOKE ALL ON DATABASE company_test_db FROM PUBLIC;
GRANT CONNECT ON DATABASE company_test_db TO nl2sql_reader;
