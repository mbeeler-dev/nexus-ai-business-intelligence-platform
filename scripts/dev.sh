#!/usr/bin/env bash
# Runs the API on :8000 and the web app on :3000. Ctrl+C stops both.
set -euo pipefail
cd "$(dirname "$0")/.."
trap 'kill $(jobs -p) 2>/dev/null || true' EXIT
(cd backend && exec uv run uvicorn app.main:app --reload --port 8000) &
(cd frontend && exec npm run dev) &
wait
