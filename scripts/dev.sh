#!/usr/bin/env bash
# Local development without Docker: PostgreSQL + migrations + API (:8000, reload) + web (:3000, dev server).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
[ -f "$ROOT/.env" ] || { echo "Copy .env.example to .env and fill in the secrets first."; exit 1; }
bash "$ROOT/scripts/db-setup.sh"
# Install Python packages only when the environment is missing (.devcontainer/setup.sh may have built it with pip).
cd "$ROOT/backend" && { [ -x .venv/bin/uvicorn ] || uv sync -q; } && .venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 & API=$!
cd "$ROOT/frontend" && pnpm install --silent && pnpm dev -p 3000 & WEB=$!
trap 'kill $API $WEB 2>/dev/null || true' EXIT INT TERM
echo "API: http://127.0.0.1:8000/api/docs   Web: http://localhost:3000"
wait
