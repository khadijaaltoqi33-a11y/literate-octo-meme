#!/usr/bin/env bash
# Create the fictional demo accounts (idempotent). Refuses to run when APP_ENV=production.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend" && .venv/bin/python -m app.demo.seed
