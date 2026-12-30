# NEXUS AI

Business intelligence that shows its work. NEXUS AI computes company performance from stored records and lets you open any headline number to see its formula, inputs and source tables. AI agents, document search and workflow automation are being added in later phases.

**Status: phase 1 of 6.** The data platform and executive dashboard work. **There is no language model in the app yet**, and unbuilt modules say so on screen. [PROJECT_STATUS.md](PROJECT_STATUS.md) has the exact state.

![Command Center](docs/command-center.png)

## What works today

- **Command Center:** revenue, profit, acquisition cost, customer value, conversion and retention, with date filters and comparisons kept in the URL.
- **Metric inspector:** every headline figure opens to its formula, inputs, counting rules and source tables.
- **Question bar:** answers metric questions such as "Profit last quarter". It matches known metrics and periods, and declines anything it can't parse in full.
- **Forecast:** three models compete in a rolling backtest. The most accurate one is used, even when it is a plain baseline, and all scores are shown.
- **Alerts:** fixed rules find loss-making channels, falling categories, faulty products, slow delivery and low stock. Each alert shows its evidence and rule.
- **Security:** password hashing, HTTP-only sessions, four roles, organization isolation enforced by queries and database keys, and an audit log.

All demo data is synthetic. Apex Performance Supply is a fictional company, and [docs/DATASET.md](docs/DATASET.md) explains how its history is generated.

## Run it on a Mac

No Docker or API keys needed.

```bash
brew install uv node postgresql@17
brew services start postgresql@17
export PATH="$(brew --prefix)/opt/postgresql@17/bin:$PATH"

scripts/setup.sh   # dependencies, .env with generated secrets, database, demo data
scripts/dev.sh     # API on :8000, web app on :3000
```

Open <http://localhost:3000> and choose **Explore the demo**. To sign in as the owner, use the email and password that setup wrote to `.env`.

On Linux, install the same tools with your package manager. If PostgreSQL asks for a password on localhost, set the full address first:

```bash
export NEXUS_DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/nexus
```

## Test it

```bash
cd frontend && npx playwright install chromium && cd ..   # once
scripts/test.sh
```

This runs everything CI runs: formatting, linting, strict type checks, a migration check, backend tests on a real PostgreSQL database, a production build and browser tests. Stop `dev.sh` first, because the browser tests use port 8000.

Metric tests recompute each expected value separately in pandas from the generated records, rather than copying the API's output.

## Stack

| Part | Choice |
| --- | --- |
| Web | Next.js App Router, TypeScript, Tailwind CSS, shadcn-style components on Radix, TanStack Query, Recharts, Framer Motion |
| API | FastAPI, Pydantic, SQLAlchemy, Alembic, structlog |
| Data | PostgreSQL, NumPy, pandas |
| Checks | Pytest, Playwright, Ruff, mypy, ESLint, GitHub Actions |

LangGraph, pgvector, Redis, scikit-learn and React Flow join in the phase that first needs them.

## Documentation

- [Architecture and phase plan](docs/ARCHITECTURE.md)
- [Synthetic dataset](docs/DATASET.md)
- [Project status](PROJECT_STATUS.md)
- API reference: <http://localhost:3000/api/docs> while the app runs

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `Missing: psql` | Homebrew does not link versioned PostgreSQL. Run the `export PATH` line above, and add it to `~/.zshrc`. |
| `Can't reach PostgreSQL` | `brew services start postgresql@17`, then run setup again. |
| `role "..." does not exist` | `createuser -s "$(whoami)"`, or put a username in `NEXUS_DATABASE_URL` in `.env`. |
| The page says the API is not responding | Check the `dev.sh` output. The API needs port 8000 free: `lsof -i :8000`. |
| "Demo mode is off" | Set `NEXUS_DEMO_MODE=true` in `.env` and restart. |
| Demo data looks wrong | `cd backend && uv run python -m app.seed.load --reset`. This deletes and rebuilds the demo company, including decisions logged in it. |
| Signed out after changing `.env` | A new `NEXUS_JWT_SECRET` ends every session. Sign in again. |
