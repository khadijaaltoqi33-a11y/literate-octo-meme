#!/usr/bin/env bash
# Local development PostgreSQL (no Docker). Creates a cluster under $PGDATA_DIR, starts it on 127.0.0.1:5432,
# then creates roles + databases (dafter, dafter_test). Safe to re-run.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
set -a; [ -f "$ROOT/.env" ] && . "$ROOT/.env"; set +a
PGBIN="${PGBIN:-$(ls -d /usr/lib/postgresql/*/bin | sort -V | tail -1)}"
PGDATA_DIR="${PGDATA_DIR:-/var/lib/dafter-pg}"
PGPORT="${PGPORT:-5432}"
RUN_AS=""
[ "$(id -u)" = "0" ] && RUN_AS="runuser -u postgres --"

if [ ! -s "$PGDATA_DIR/PG_VERSION" ]; then
  mkdir -p "$PGDATA_DIR"; [ -n "$RUN_AS" ] && chown postgres:postgres "$PGDATA_DIR"
  $RUN_AS "$PGBIN/initdb" -D "$PGDATA_DIR" -U postgres --auth-local=trust --auth-host=scram-sha-256 -E UTF8 --locale=C.UTF-8 >/dev/null
  echo "Initialized cluster at $PGDATA_DIR"
fi
if ! $RUN_AS "$PGBIN/pg_ctl" -D "$PGDATA_DIR" status >/dev/null 2>&1; then
  $RUN_AS "$PGBIN/pg_ctl" -D "$PGDATA_DIR" -l "$PGDATA_DIR/server.log" -o "-p $PGPORT -k /tmp -c listen_addresses=127.0.0.1" -w start
fi
cd /tmp
POSTGRES_USER=postgres PGHOST=/tmp PGPORT=$PGPORT DAFTER_DATABASES="dafter dafter_test" \
  $RUN_AS env DAFTER_MIGRATOR_PASSWORD="$DAFTER_MIGRATOR_PASSWORD" DAFTER_APP_PASSWORD="$DAFTER_APP_PASSWORD" \
  POSTGRES_USER=postgres PGHOST=/tmp PGPORT=$PGPORT DAFTER_DATABASES="dafter dafter_test" \
  bash "$ROOT/infra/db/01-roles.sh"
