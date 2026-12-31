# Project status

**Phase 3 of 6 is built and tested, except for a run against a real AI model.** Last updated December 31, 2026.

## Completed

### Phase 1: platform and dashboard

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

### Phase 2: assistant and knowledge base

- One interface over Claude, OpenAI-compatible APIs and Ollama
- Assistant with eight read-only tools over the phase 1 services and documents
- Answers split into facts, calculations, assumptions and recommendations, with sources
- Figures checked against their cited sources outside the model
- Lookup mode without a model, labelled as such on every answer
- Stored conversations with model, tokens, cost and time per answer
- Upload of PDF, DOCX, XLSX, CSV, TXT and JSON, with access levels and duplicate detection
- Local embeddings and hybrid search on pgvector
- Flagging and withholding of passages that read like instructions to an AI
- Search test that anyone can run from the Knowledge Base page

### Phase 3: agents, approvals and market research

- Nine agents (Executive, Marketing, Sales, Research, Financial, Customer Intelligence, Data Science, Quality Assurance, Governance), each with its own role, tools, and input and output format
- LangGraph orchestration with parallel specialists
- Per-agent retries, tool rounds, token budget, model and off switch
- Live network and activity list from recorded events, with step-through of finished runs
- Stored history with status, attempts, time, tokens and cost per agent, plus how many figures passed the source check
- Run cancellation and an emergency stop for all agents
- Agent status, completed tasks and waiting approvals on the Command Center
- Approval Center: policy checks, 72-hour expiry, one-time execution, notes and audit entries
- Market Research: pages saved from allowed sites, quoted and cited with links
- A no-model mode for all of it, labelled as fixed rules

## Test results

December 31, 2026, on Ubuntu 24.04 with PostgreSQL 16, Python 3.13 and Node 22, from a clean copy using `scripts/setup.sh` and `scripts/test.sh`:

| Check | Result |
| --- | --- |
| Backend tests | 155 passed |
| Browser tests | 18 passed (15 desktop, 3 phone) |
| Ruff, mypy strict, ESLint, TypeScript | Clean |
| Migration matches models | Yes |

Forecast backtest on the synthetic data (12 weeks ahead, 6 starting points, lower is better):

| Model | WAPE |
| --- | ---: |
| Same week last year (used) | 19.5% |
| Recent average | 21.6% |
| Trend and season | 24.0% |

Search test on the sample documents (28 answerable questions, 8 unanswerable):

| Search | Right passage first | In top five | Mean reciprocal rank | Unanswerable declined |
| --- | ---: | ---: | ---: | ---: |
| Hybrid (used) | 78.6% | 100% | 0.88 | 87.5% |
| Meaning only | 78.6% | 100% | 0.86 | 87.5% |
| Words only | 60.7% | 92.9% | 0.74 | 50.0% |

Settings were tuned on these same questions, so the scores are optimistic. Hybrid barely beats meaning-only search on a set this small. The one failure is "When does the dental insurance plan renew?", which wrongly returns a passage.

## Current limitations

- **No real model has answered yet.** The Claude and OpenAI-compatible adapters were tested with their real SDKs against simulated replies, and the full app, agents included, against a stand-in Ollama server. Answer quality is unmeasured, and so is the cost of a real agent run.
- The figure check compares numbers, not meaning. A sentence can misread its source and still pass.
- The instruction filter matches known patterns and will miss others.
- **Approved emails are not sent.** No email service is connected, and the approval says so. Logging a decision is the only action that is carried out.
- Without a model, agents are chosen by matching words, and only critical alerts lead to proposals.
- The per-agent "Verified" count measures whether figures match their sources, not whether the advice is good.
- Runs execute inside one API process, two at a time. A restart fails unfinished runs.
- Page fetching was tested on allowed GitHub pages. The default research sites could not be reached from the development environment.
- Research pages are saved copies and don't refresh by themselves. Adding the same address again updates one.
- Live answers appear all at once, without streaming, and can take up to two minutes per model call.
- Scanned PDFs are refused, because there is no text recognition. Search is tuned for English.
- 7 of 14 navigation items are not built. They open a page that states the planned phase and scope.
- The dashboard shows no workflow status or time savings, because nothing produces them yet.
- Setup has not been run on an Apple Silicon Mac.
- Rate limiting is held in memory, so it covers one API process.
- Signing out clears the browser's cookie. A copied token stays valid until it expires (8 hours) or the user is deactivated.
- Users can only be created by the seed command.
- Amounts are always shown in US dollars.
- shadcn components were written by hand to its conventions, because its registry was unreachable during development.
- `npm install` prints peer warnings, because Next.js's ESLint plugins do not list ESLint 10 yet. Linting works.

## Next: phase 4

1. Churn, lead conversion and revenue models, validated on later periods against baselines
2. Customer segments and anomaly detection
3. Simulation Lab
4. Marketing, Sales and Financial Intelligence pages

Still open from phases 2 and 3: a run against a real AI model, once an API key is set up.

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) has the full phase plan.
