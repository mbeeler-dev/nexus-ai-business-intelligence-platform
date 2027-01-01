#!/usr/bin/env bash
# Installs everything for local development. No Docker. Safe to run again.
set -euo pipefail
cd "$(dirname "$0")/.."

missing=()
for tool in uv node npm psql openssl; do
  command -v "$tool" >/dev/null || missing+=("$tool")
done
if ((${#missing[@]})); then
  echo "Missing: ${missing[*]}"
  echo "On a Mac: brew install uv node postgresql@17 pgvector && brew services start postgresql@17"
  echo "Then add psql to your PATH: export PATH=\"\$(brew --prefix)/opt/postgresql@17/bin:\$PATH\""
  exit 1
fi

if [[ ! -f .env ]]; then
  url="${NEXUS_DATABASE_URL:-postgresql+psycopg://localhost:5432/nexus}"
  (
    umask 077
    cat >.env <<ENV
NEXUS_ENV=development
NEXUS_DATABASE_URL=$url
NEXUS_JWT_SECRET=$(openssl rand -hex 32)
NEXUS_ADMIN_EMAIL=owner@apex.example
NEXUS_ADMIN_PASSWORD=$(openssl rand -hex 12)
NEXUS_DEMO_MODE=true
ENV
  )
  echo "Created .env with generated secrets."
fi
# Encrypts the keys of connected services. Never replaced, because what it locked would be lost.
if ! grep -q '^NEXUS_ENCRYPTION_KEY=.' .env; then
  printf '\nNEXUS_ENCRYPTION_KEY=%s\n' "$(openssl rand -hex 32)" >>.env
  echo "Added an encryption key to .env."
fi

url="${NEXUS_DATABASE_URL:-$(sed -n 's/^NEXUS_DATABASE_URL=//p' .env)}"
url="${url/+psycopg/}"
database="${url##*/}"
if ! psql "${url%/*}/postgres" -qc "select 1" >/dev/null; then
  echo "Can't reach PostgreSQL. Start it, or set NEXUS_DATABASE_URL in .env."
  exit 1
fi
if ! psql "$url" -qc "select 1" >/dev/null 2>&1; then
  psql "${url%/*}/postgres" -qc "create database \"$database\""
  echo "Created database $database."
fi

if [[ -z "$(psql "$url" -Atqc "select 1 from pg_available_extensions where name = 'vector'")" ]]; then
  echo "PostgreSQL is missing the pgvector extension, which document search needs."
  echo "On a Mac: brew install pgvector. On Ubuntu: apt install postgresql-<version>-pgvector."
  exit 1
fi

# The second step downloads the search model once (80 MB) and checks its fingerprint.
(cd backend && uv sync --quiet && uv run python -m app.services.embeddings)
(cd backend && uv run alembic upgrade head && uv run python -m app.seed.load)
(cd frontend && npm ci --no-fund --no-audit --loglevel=error)

echo
echo "Ready. Run scripts/dev.sh, then open http://localhost:3000"
echo "The owner sign-in is in .env (NEXUS_ADMIN_EMAIL, NEXUS_ADMIN_PASSWORD)."
