#!/usr/bin/env bash
# Writes the .env that compose.yaml needs on a server. Usage: scripts/server-env.sh <domain> <owner email>
set -euo pipefail
cd "$(dirname "$0")/.."
if (($# != 2)); then
  echo "Usage: scripts/server-env.sh <domain> <owner email>"
  exit 1
fi
if [[ -f .env ]]; then
  echo ".env already exists. Its keys protect saved data, so it was left alone."
  exit 1
fi
umask 077
cat >.env <<ENV
NEXUS_DOMAIN=$1
NEXUS_DB_PASSWORD=$(openssl rand -hex 24)
NEXUS_JWT_SECRET=$(openssl rand -hex 32)
NEXUS_ENCRYPTION_KEY=$(openssl rand -hex 32)
NEXUS_ADMIN_EMAIL=$2
NEXUS_ADMIN_PASSWORD=$(openssl rand -hex 12)
NEXUS_DEMO_MODE=true
ENV
echo "Created .env with new secrets. The owner's password is in it. Keep a copy somewhere safe."
