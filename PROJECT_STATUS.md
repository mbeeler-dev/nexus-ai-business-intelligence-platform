# Project status

**Phase 1 of 6 is complete.** Last updated December 30, 2026.

## Completed

- PostgreSQL schema with migrations and organization-scoped keys
- Reproducible synthetic dataset: 10,000 customers, 30,000 orders, 24 months
- Sign-in, four roles, read-only demo access, audit log, login throttling
- Six traceable headline metrics, performance chart, channel and category breakdowns
- Revenue forecast selected by backtest, with uncertainty range
- Rule-based alerts with evidence
- Deterministic question bar
- Decision log (analyst role and above)
- Design system, original logo, dark and light themes, responsive layout, 14-item navigation
- Setup, development and test scripts without Docker, and a CI workflow

## Test results

December 30, 2026, on Ubuntu 24.04 with PostgreSQL 16, Python 3.13 and Node 22, from a clean copy using `scripts/setup.sh` and `scripts/test.sh`:

| Check | Result |
| --- | --- |
| Backend tests | 52 passed |
| Browser tests | 10 passed (9 desktop, 1 phone) |
| Ruff, mypy strict, ESLint, TypeScript | Clean |
| Migration matches models | Yes |

Forecast backtest on the synthetic data (12 weeks ahead, 6 starting points, lower is better):

| Model | WAPE |
| --- | ---: |
| Same week last year (used) | 19.5% |
| Recent average | 21.6% |
| Trend and season | 24.0% |

## Current limitations

- **No AI yet.** No language model, agent, embedding or trained classifier is in the app.
- 12 of 14 navigation items are not built. They open a page that states the planned phase and scope.
- The dashboard shows no agent status, approvals, workflows or time savings, because nothing produces them yet.
- Setup has not been run on an Apple Silicon Mac, and the CI workflow has not run on GitHub.
- Login throttling is held in memory, so it covers one API process.
- Signing out clears the browser's cookie. A copied token stays valid until it expires (8 hours) or the user is deactivated.
- Users can only be created by the seed command.
- Amounts are always shown in US dollars.
- shadcn components were written by hand to its conventions, because its registry was unreachable during development.
- `npm install` prints peer warnings, because Next.js's ESLint plugins do not list ESLint 10 yet. Linting works.

## Next: phase 2

1. Model provider interface for Claude, OpenAI-compatible APIs and Ollama
2. Assistant that calls the phase 1 services as tools, with stored history
3. Document upload, parsing, chunking, embeddings and hybrid search on pgvector
4. Citations, and labels for facts, calculations, assumptions and recommendations
5. A first retrieval evaluation set

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) has the full phase plan.
