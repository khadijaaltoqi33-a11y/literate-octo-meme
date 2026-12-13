#!/usr/bin/env bash
# Creates the DAFTER AI database roles and databases.
# Used by docker-entrypoint-initdb.d (Docker Compose) and by scripts/db-setup.sh (local).
# Roles:
#   dafter_migrator  owns the schema; BYPASSRLS; runs migrations, seeding and admin maintenance only (never the API).
#   dafter_app       used by the API at runtime; NOBYPASSRLS, not table owner -> Row-Level Security applies.
set -euo pipefail
: "${DAFTER_MIGRATOR_PASSWORD:?set DAFTER_MIGRATOR_PASSWORD}"
: "${DAFTER_APP_PASSWORD:?set DAFTER_APP_PASSWORD}"
DBS="${DAFTER_DATABASES:-dafter}"

psql -v ON_ERROR_STOP=1 --username "${POSTGRES_USER:-postgres}" --dbname postgres \
  -v mig_pw="$DAFTER_MIGRATOR_PASSWORD" -v app_pw="$DAFTER_APP_PASSWORD" <<'SQL'
SELECT 'CREATE ROLE dafter_migrator LOGIN BYPASSRLS' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='dafter_migrator') \gexec
SELECT 'CREATE ROLE dafter_app LOGIN NOBYPASSRLS' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='dafter_app') \gexec
ALTER ROLE dafter_migrator WITH LOGIN BYPASSRLS PASSWORD :'mig_pw';
ALTER ROLE dafter_app WITH LOGIN NOBYPASSRLS NOSUPERUSER PASSWORD :'app_pw';
SQL

for db in $DBS; do
  psql -v ON_ERROR_STOP=1 --username "${POSTGRES_USER:-postgres}" --dbname postgres <<SQL
SELECT 'CREATE DATABASE $db OWNER dafter_migrator' WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname='$db') \gexec
SQL
  psql -v ON_ERROR_STOP=1 --username "${POSTGRES_USER:-postgres}" --dbname "$db" <<'SQL'
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO dafter_migrator;
GRANT USAGE ON SCHEMA public TO dafter_app;
SQL
done
echo "DAFTER roles and databases ready: $DBS"
