# Project status

**Phase 5 of 6 is built and tested, except against a real AI model and real service accounts.** Last updated January 1, 2027.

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

### Phase 4: predictions and simulation

- Churn, lead conversion and customer group models, with retraining, versions and an audit entry for each training
- Tests on later periods against simple rules, with calibration, input importance and stated limits
- A version that doesn't beat the simple rule is kept but not used
- Reasons for every prediction
- Two more forecast candidates, one of them a learned model
- Unusual expense and weekly order detection, scored on planted problems
- Marketing Intelligence: campaign results, budget pace and return on the next ad dollar
- Sales Intelligence: pipeline, scored leads, customers at risk and customer groups
- Financial Intelligence: monthly profit and loss, anomalies, history and forecast
- Simulation Lab: seven business inputs and two adjustable assumptions, break-even, return on added spending, sensitivity and 5,000 simulated years
- Six new read-only tools, so the assistant and agents can use these results

### Phase 5: workflows and integrations

- Workflow Studio: drag-and-drop canvas, the same connections from the keyboard, live checks, drafts and protection against overwriting someone else's change
- Triggers by hand, schedule with time zone, signed webhook and CSV import
- 13 data sources, filters, sorting, grouping, conditions, AI steps, approvals, actions and notifications
- Retries, a separate path for failures, cancelling, and continuing a failed run from where it stopped
- Run history with each step's rows, text, tries, deliveries, model, tokens and cost
- Six working example workflows, also available as templates
- Runs that start once per key and actions that are never repeated
- Every action behind an approval that shows its exact content and account
- CSV import for leads, expenses and stock counts, with a preview and all-or-nothing saving
- Connectors for Gmail, Google Sheets, Google Analytics, Shopify, HubSpot, Slack, Stripe and webhooks, connected only after a successful test
- Encrypted service keys, and Google sign-in through OAuth with PKCE
- Notifications in the header, and workflow counts with labelled time estimates on the Command Center
- One emergency stop for agents and workflows
- Optional Redis for request limits

## Test results

January 1, 2027, on Ubuntu 24.04 with PostgreSQL 16, Python 3.13 and Node 22, from a clean copy set up with `scripts/setup.sh`, running the same checks as `scripts/test.sh`:

| Check | Result |
| --- | --- |
| Backend tests | 280 passed |
| Browser tests | 32 passed (27 desktop, 5 phone) |
| Ruff, mypy strict, ESLint, TypeScript | Clean |
| Migration matches models | Yes |

Forecast backtest on the synthetic data (12 weeks ahead, 6 starting points, lower is better):

| Model | WAPE |
| --- | ---: |
| Last year with recent growth (used) | 17.1% |
| Same week last year | 19.5% |
| Recent average | 21.6% |
| Machine learning (ridge regression) | 22.2% |
| Trend and season | 24.0% |

The growth window was one of three tried on this same backtest, so 17.1% is slightly optimistic.

Prediction models, tested on later records they never saw. AUC is the chance of ranking a true case above a false one: 0.5 is guessing, 1 is perfect.

| Model | Tested on | AUC (95% range) | Gradient boosting | Simple rule | Lead over the rule (95% range) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Churn: no order in 90 days | 3,910 customers | 0.690 (0.67–0.71) | 0.688 | 0.637 | 0.044 to 0.065 |
| Lead conversion | 405 leads | 0.722 (0.67–0.78) | 0.640 | 0.642 | 0.030 to 0.132 |

Of the tenth ranked most likely, 87% of customers didn't return (64% overall) and 60% of leads were won (34% overall). These are moderate models: useful for ordering a list, not for judging one customer.

Anomaly detector, with problems planted in a copy of the data:

| Test | Detector found | Simple rule found | Detector flagged untouched | Simple rule flagged untouched |
| --- | ---: | ---: | ---: | ---: |
| 20% rise in an expense | 98% | 92% | 14% | 20% |
| 30% drop in weekly orders | 89% | 84% | 9% | 12% |

The detector's limits were chosen with this same test. Some untouched periods it flags are real changes in the dataset.

Search test on the sample documents (28 answerable questions, 8 unanswerable):

| Search | Right passage first | In top five | Mean reciprocal rank | Unanswerable declined |
| --- | ---: | ---: | ---: | ---: |
| Hybrid (used) | 78.6% | 100% | 0.88 | 87.5% |
| Meaning only | 78.6% | 100% | 0.86 | 87.5% |
| Words only | 60.7% | 92.9% | 0.74 | 50.0% |

Settings were tuned on these same questions, so the scores are optimistic. Hybrid barely beats meaning-only search on a set this small. The one failure is "When does the dental insurance plan renew?", which wrongly returns a passage.

## Current limitations

- **No real model has answered yet.** The Claude and OpenAI-compatible adapters were tested with their real SDKs against simulated replies, and the full app, agents included, against a stand-in Ollama server. Answer quality is unmeasured, and so is the cost of a real agent run.
- **Model scores come from synthetic data.** The models partly rediscover the generator's own rules, so the scores say nothing about a real business. A real one would need retraining on its own records.
- Churn predictions need about 15 months of orders. Smaller workspaces get a message instead.
- Models are retrained by hand. Nothing watches for falling accuracy yet.
- Next-dollar ad returns come from past weeks, not from an experiment. Two of five channels are too uncertain to call.
- Price response in the Simulation Lab is an assumption, because prices never changed in the records. Uncertain inputs are drawn separately, though in reality they move together.
- The figure check compares numbers, not meaning. A sentence can misread its source and still pass.
- The instruction filter matches known patterns and will miss others.
- **No real service account has been connected.** All eight connectors were tested against simulated replies written from each service's documentation or from memory. Expect to correct details, above all for Shopify's sign-in and HubSpot's account check, which could not be looked up.
- Until Gmail is connected, approved emails are not sent, and the approval says so.
- Orders can't be imported from CSV. Leads, expenses and stock counts can.
- A workflow needs the API to be running. If a schedule was missed, it runs once afterwards, not once for each missed time.
- Without a model, workflow AI steps follow rules: agents use fixed lookups, sorting uses your keywords, and drafts fill in your text.
- Time savings are a person's own estimate for each workflow, never measured.
- Without a model, agents are chosen by matching words, and only critical alerts lead to proposals.
- The per-agent "Verified" count measures whether figures match their sources, not whether the advice is good.
- Runs execute inside one API process, two at a time. A restart fails unfinished agent runs. Workflow runs continue.
- Page fetching was tested on allowed GitHub pages. The default research sites could not be reached from the development environment.
- Research pages are saved copies and don't refresh by themselves. Adding the same address again updates one.
- Live answers appear all at once, without streaming, and can take up to two minutes per model call.
- Scanned PDFs are refused, because there is no text recognition. Search is tuned for English.
- AI Observatory is not built. It opens a page that states the planned phase and scope.
- Setup has not been run on an Apple Silicon Mac.
- Rate limiting is held in memory unless Redis is set up. Agents and workflows need a single API process.
- Signing out clears the browser's cookie. A copied token stays valid until it expires (8 hours) or the user is deactivated.
- Users can only be created by the seed command.
- Amounts are always shown in US dollars.
- shadcn components were written by hand to its conventions, because its registry was unreachable during development.
- `npm install` prints peer warnings, because Next.js's ESLint plugins do not list ESLint 10 yet. Linting works.

## Next: phase 6

1. AI Observatory: model calls, cost, speed, failures and answer quality over time
2. A fixed evaluation set and regression tests for the assistant and agents
3. Security hardening, including row-level security, and performance work
4. Public deployment and portfolio material

Still open: a run against a real AI model, and a test of each connector with a real account.

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) has the full phase plan.
