#!/usr/bin/env bash
# Create the fictional demo accounts + 12 months of synthetic transactions (idempotent). `--reset` regenerates
# the demo businesses' financial data only. Refuses to run when APP_ENV=production.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend" && .venv/bin/python -m app.demo.seed "$@"
