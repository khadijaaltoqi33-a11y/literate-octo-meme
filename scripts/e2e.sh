#!/usr/bin/env bash
# End-to-end tests against an ISOLATED stack: API on :8001 using the dafter_test database (re-migrated and
# seeded with fictional demo accounts), web on :3001. Your development database is not touched.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
set -a; . "$ROOT/.env"; set +a
export APP_ENV=test DEMO_MODE=true CORS_ORIGINS="http://localhost:3001" LOGIN_RATE_LIMIT="60/minute" REGISTER_RATE_LIMIT="60/minute"
cd "$ROOT/backend"
.venv/bin/alembic downgrade base >/dev/null && .venv/bin/alembic upgrade head >/dev/null
.venv/bin/python -m app.demo.seed >/dev/null
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8001 > /tmp/dafter-e2e-api.log 2>&1 & API_PID=$!
cd "$ROOT/frontend"
export NEXT_DIST_DIR=.next-e2e API_INTERNAL_URL=http://127.0.0.1:8001
pnpm -s build >/dev/null
pnpm -s exec next start -p 3001 > /tmp/dafter-e2e-web.log 2>&1 & WEB_PID=$!
trap 'kill $API_PID $WEB_PID 2>/dev/null || true' EXIT
for i in $(seq 1 30); do curl -sf http://localhost:3001/login >/dev/null && curl -sf http://127.0.0.1:8001/health >/dev/null && break; sleep 1; done
mkdir -p "$ROOT/docs/screenshots/phase1" "$ROOT/docs/screenshots/phase2" "$ROOT/docs/screenshots/phase3" "$ROOT/docs/screenshots/phase4" "$ROOT/docs/screenshots/phase5" "$ROOT/docs/screenshots/phase6" "$ROOT/docs/screenshots/phase7" "$ROOT/docs/screenshots/branding"
DEMO_ACCOUNT_PASSWORD="$DEMO_ACCOUNT_PASSWORD" E2E_BASE_URL=http://localhost:3001 pnpm -s exec playwright test --trace off "$@"
