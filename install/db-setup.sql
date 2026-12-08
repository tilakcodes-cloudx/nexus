-- NEXUS application database role. Run as the Postgres owner (nexus) in the nexus database.
-- The caller must first send a line:   \set pw '<password>'
-- Safe to run again: it creates the role if missing, then (re)applies attributes, password and rights.
SELECT format('CREATE ROLE nexus_app LOGIN CREATEROLE NOSUPERUSER PASSWORD %L', :'pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexus_app') \gexec
ALTER ROLE nexus_app WITH LOGIN CREATEROLE NOSUPERUSER PASSWORD :'pw';
GRANT CREATE ON DATABASE nexus TO nexus_app;
GRANT USAGE, CREATE ON SCHEMA public TO nexus_app;
