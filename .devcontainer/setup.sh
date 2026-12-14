#!/usr/bin/env bash
# One-time preparation of the DAFTER AI dev container (safe to re-run).
# Creates .env with fresh random secrets (never committed), installs PostgreSQL 16, uv and pnpm,
# installs dependencies, creates the database, runs migrations and loads the fictional demo data.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
echo "==> [1/6] System packages (PostgreSQL 16)"
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq postgresql-16 >/dev/null
sudo pg_ctlcluster 16 main stop 2>/dev/null || true   # the project runs its own cluster on port 5432

echo "==> [2/6] uv and pnpm"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
corepack enable 2>/dev/null || sudo corepack enable 2>/dev/null || npm install -g pnpm@10
corepack prepare pnpm@10.28.0 --activate 2>/dev/null || true

echo "==> [3/6] .env"
if [ ! -f .env ]; then
  gen() { python3 -c "import secrets;print(secrets.token_urlsafe(32))"; }
  cp .env.example .env
  sed -i \
    -e "s|^DAFTER_MIGRATOR_PASSWORD=.*|DAFTER_MIGRATOR_PASSWORD=$(gen)|" \
    -e "s|^DAFTER_APP_PASSWORD=.*|DAFTER_APP_PASSWORD=$(gen)|" \
    -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(gen)|" \
    -e "s|^JWT_SECRET=.*|JWT_SECRET=$(gen)|" \
    -e "s|^DEMO_ACCOUNT_PASSWORD=.*|DEMO_ACCOUNT_PASSWORD=$(gen)|" \
    -e "s|^DEMO_MODE=.*|DEMO_MODE=true|" .env
  echo "    created .env with random secrets (demo password: see DEMO_ACCOUNT_PASSWORD in .env)"
fi
# GitHub Codespaces serves the app at https://<name>-3000.<domain>: allow that origin (CSRF/CORS check).
if [ -n "${CODESPACE_NAME:-}" ]; then
  url="https://${CODESPACE_NAME}-3000.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
  sed -i -e "s|^CORS_ORIGINS=.*|CORS_ORIGINS=http://localhost:3000,${url}|" \
         -e "s|^PUBLIC_APP_URL=.*|PUBLIC_APP_URL=${url}|" .env
  echo "    Codespaces origin allowed: ${url}"
fi

echo "==> [4/6] Python and Node dependencies (retries on slow networks)"
# Some containers resolve IPv6 addresses but cannot route IPv6; uv then times out instead of falling back to IPv4.
# Prefer IPv4 in address resolution (standard glibc setting, harmless where IPv6 works).
if ! grep -q "^precedence ::ffff:0:0/96 100" /etc/gai.conf 2>/dev/null; then
  echo "precedence ::ffff:0:0/96 100" | sudo tee -a /etc/gai.conf >/dev/null
fi
for v in 4 6; do
  code=$(curl -$v -s -o /dev/null -w "%{http_code}" --max-time 8 https://files.pythonhosted.org/ 2>/dev/null) || true
  echo "    network check (IPv$v) files.pythonhosted.org -> ${code:-000} (000 = no connection)"
done
export UV_HTTP_TIMEOUT=180 UV_CONCURRENT_DOWNLOADS=2
retry() { for i in 1 2 3 4; do "$@" && return 0; echo "    attempt $i failed, retrying in $((i * 10))s..."; sleep $((i * 10)); done; return 1; }
(cd backend && retry uv sync -q)
(cd frontend && retry pnpm install --silent)

echo "==> [5/6] Database + migrations"
bash scripts/db-setup.sh
(cd backend && .venv/bin/alembic upgrade head)

echo "==> [6/6] Fictional demo data (about 1 minute)"
bash scripts/seed-demo.sh

echo
echo "Demo accounts password:  grep DEMO_ACCOUNT_PASSWORD .env   (or use one-click sign-in at /demo)"
echo "Ready. Start the app with:  bash scripts/dev.sh   (or VS Code: Terminal > Run Task > تشغيل دفتر)"
