#!/usr/bin/env bash
# Every check CI runs. The end-to-end tests need the database that setup.sh seeds.
set -euo pipefail
cd "$(dirname "$0")/.."
(cd backend && uv run ruff format --check . && uv run ruff check . && uv run mypy app && uv run alembic check && uv run pytest -q)
(cd frontend && npm run lint && npm run typecheck && npm run build && npx playwright test)
