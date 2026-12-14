#!/usr/bin/env bash
# Backend unit/integration tests (dafter_test DB) + frontend type-check, lint and build.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend"
.venv/bin/ruff check app tests
.venv/bin/python -m pytest -q
cd "$ROOT/frontend"
pnpm -s exec tsc --noEmit
pnpm -s test
pnpm -s lint
pnpm -s build >/dev/null
echo "frontend: unit tests, typecheck, lint, build OK"
