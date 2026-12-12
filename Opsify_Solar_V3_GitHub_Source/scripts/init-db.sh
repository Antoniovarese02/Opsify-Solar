#!/bin/bash
set -euo pipefail
(cd /snapshot && sha256sum -c SHA256SUMS)
pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --single-transaction --exit-on-error --no-owner --no-acl /snapshot/opsify_solar.dump
psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -v reader_password="$READER_PASSWORD" <<'SQL'
CREATE ROLE opsify_reader LOGIN PASSWORD :'reader_password';
GRANT CONNECT ON DATABASE opsify_solar TO opsify_reader;
REVOKE TEMPORARY ON DATABASE opsify_solar FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public, bi TO opsify_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public, bi TO opsify_reader;
ALTER ROLE opsify_reader IN DATABASE opsify_solar SET default_transaction_read_only TO on;
ALTER ROLE opsify_reader IN DATABASE opsify_solar SET statement_timeout TO '30s';
ALTER ROLE opsify_reader IN DATABASE opsify_solar SET timezone TO 'UTC';
SQL
vacuumdb -U "$POSTGRES_USER" --analyze-only -d "$POSTGRES_DB"
