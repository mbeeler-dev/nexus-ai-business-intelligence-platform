# NEXUS AI

Business intelligence that shows its work. NEXUS AI computes company performance from stored records and lets you open any headline number to see its formula, inputs and source tables. Its assistant and nine agents work from the same calculations and from your documents, and cite both. Agents can only propose actions; a person approves each one. Predictions and workflow automation come in later phases.

**Status: phase 3 of 6.** The dashboard, assistant, knowledge base, agents, approvals and market research work. Unbuilt modules say so on screen. **The live AI mode has only been tested against simulated provider replies so far**, not against a real model. [PROJECT_STATUS.md](PROJECT_STATUS.md) has the exact state.

![Command Center](docs/command-center.png)

## What works today

- **Command Center:** revenue, profit, acquisition cost, customer value, conversion and retention, with date filters and comparisons kept in the URL.
- **Metric inspector:** every headline figure opens to its formula, inputs, counting rules and source tables.
- **Question bar:** answers metric questions such as "Profit last quarter". It matches known metrics and periods, and declines anything it can't parse in full.
- **Forecast:** three models compete in a rolling backtest. The most accurate one is used, even when it is a plain baseline, and all scores are shown.
- **Alerts:** fixed rules find loss-making channels, falling categories, faulty products, slow delivery and low stock. Each alert shows its evidence and rule.
- **Assistant:** labels every statement as a fact, calculation, assumption or recommendation, with sources you can open. Code outside the model checks each cited figure against its source and marks the ones that don't match as "Not verified". Without a model it falls back to metric lookups and word-for-word quotes, and says so.
- **AI Workforce:** an Executive agent splits an objective between six specialists that work in parallel. Quality Assurance reviews their findings and Governance reviews any action they propose. The network is drawn from recorded events, and you can step through a finished run. Without a model, the agents follow fixed lookups and rules, and say so.
- **Agent limits:** each agent has its own tools, retries, token budget and off switch, enforced in code. An administrator can stop them all at once.
- **Approval Center:** proposed actions wait for an administrator and expire after 72 hours. Approving can add an entry to the decision log. Emails can be approved but **aren't sent**, because no email service is connected.
- **Market Research:** saves public pages from sites you allow, then answers from those copies with links to the originals.
- **Knowledge base:** reads PDF, DOCX, XLSX, CSV, TXT, JSON and HTML. Search combines meaning and exact words, runs on your machine, and respects each document's access level.
- **Search test:** scores the live search on 36 fixed questions, including eight it should decline.
- **Security:** password hashing, HTTP-only sessions, four roles, organization isolation enforced by queries and database keys, and an audit log.

![AI Workforce](docs/ai-workforce.png)

All demo data is synthetic. Apex Performance Supply is a fictional company, and [docs/DATASET.md](docs/DATASET.md) explains how its history is generated.

## Run it on a Mac

No Docker or API keys needed. Setup downloads an 80 MB search model once.

```bash
brew install uv node postgresql@17 pgvector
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

## Connect an AI model

The app works without one: the assistant looks things up, and the agents follow fixed steps. To have a model plan the lookups and write the answers, set these in `.env` and restart:

| Provider | Settings |
| --- | --- |
| Claude | `NEXUS_AI_PROVIDER=anthropic`, and sign in as shown below |
| OpenAI, or any compatible API | `NEXUS_AI_PROVIDER=openai`, `NEXUS_AI_MODEL`, `NEXUS_AI_API_KEY`, and `NEXUS_AI_BASE_URL` if it isn't OpenAI |
| Ollama, on your own machine | `NEXUS_AI_PROVIDER=ollama`, `NEXUS_AI_MODEL` set to a model that supports tools |

```bash
ant auth login   # or set NEXUS_AI_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

Sign in as the owner to use it. Demo visitors never reach the model, so a public demo can't spend your budget. Questions, metric results and matching passages go to the provider you choose; with Ollama they stay on your machine. The default Claude model keeps data for 30 days.

One agent run makes many model calls, so it costs more than one assistant question. The AI Workforce page shows tokens and cost per agent, and you can lower each agent's token budget there.

![Assistant](docs/assistant.png)
![Approval Center](docs/approval-center.png)
![Knowledge Base](docs/knowledge-base.png)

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
| Web | Next.js App Router, TypeScript, Tailwind CSS, shadcn-style components on Radix, TanStack Query, Recharts, React Flow, Framer Motion |
| API | FastAPI, Pydantic, SQLAlchemy, Alembic, structlog |
| Data | PostgreSQL with pgvector, NumPy, pandas |
| AI | LangGraph, Anthropic and OpenAI SDKs behind one interface, all-MiniLM-L6-v2 embeddings on ONNX Runtime |
| Checks | Pytest, Playwright, Ruff, mypy, ESLint, GitHub Actions |

Redis and scikit-learn join in the phase that first needs them.

## Documentation

- [Architecture and phase plan](docs/ARCHITECTURE.md)
- [Synthetic dataset](docs/DATASET.md)
- [Project status](PROJECT_STATUS.md)
- API reference: <http://localhost:3000/api/docs> while the app runs

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `Missing: psql` | Homebrew does not link versioned PostgreSQL. Run the `export PATH` line above, and add it to `~/.zshrc`. |
| `PostgreSQL is missing the pgvector extension` | `brew install pgvector`, restart PostgreSQL, then run setup again. |
| "Document search needs its embedding model" | `cd backend && uv run python -m app.services.embeddings` |
| `Can't reach PostgreSQL` | `brew services start postgresql@17`, then run setup again. |
| `role "..." does not exist` | `createuser -s "$(whoami)"`, or put a username in `NEXUS_DATABASE_URL` in `.env`. |
| The page says the API is not responding | Check the `dev.sh` output. The API needs port 8000 free: `lsof -i :8000`. |
| "Demo mode is off" | Set `NEXUS_DEMO_MODE=true` in `.env` and restart. |
| Demo data looks wrong | `cd backend && uv run python -m app.seed.load --reset`. This deletes and rebuilds the demo company, including its decisions, uploaded documents, conversations and agent runs. |
| "Pages can only come from: ..." | Add the exact host name to `NEXUS_RESEARCH_HOSTS` in `.env` and restart. |
| Signed out after changing `.env` | A new `NEXUS_JWT_SECRET` ends every session. Sign in again. |
