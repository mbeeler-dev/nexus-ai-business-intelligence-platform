# Architecture

## As built

```mermaid
flowchart LR
  B[Browser] -->|same origin| N[Next.js]
  N -->|/api rewrite| A[FastAPI]
  subgraph API
    A --> G[Session and role check]
    G --> R[Routes]
    R --> M[metrics]
    R --> F[forecast]
    R --> I[insights]
    R --> Q[ask]
    R --> K[knowledge]
    R --> C[assistant]
    R --> W[Agent runs]
    R --> AP[approvals]
    R --> OB[observatory]
    R --> EV[Fixed test]
    EV -->|asks the same questions| C
    EV --> W
    R --> PR[predictions]
    R --> WF[Workflow engine]
    R --> IN[Integrations and imports]
    CK[Clock, every 20 seconds] --> WF
    WF -->|asks| AP
    WF --> W
    WF --> T2[Data sources]
    WF -->|approved only| IN
    T2 --> M
    T2 --> PR
    T2 --> IN
    R --> X[marketing, anomalies, simulation]
    C --> T[Read-only tools]
    W --> T
    W -->|proposes| AP
    T --> M
    T --> F
    T --> I
    T --> K
    T --> O[operations]
    T --> PR
    T --> X
    PR --> CL[classifier]
    X --> M
    F --> M
    I --> M
    Q --> M
  end
  C <-->|only if configured| L[Claude, OpenAI-compatible or Ollama]
  W <-->|only if configured| L
  IN <-->|only if connected| SV[Gmail, Sheets, Analytics, Shopify, HubSpot, Slack, Stripe, webhooks]
  IN --> P
  WF -->|every step| P
  K --> E[Local embedding model]
  K --> P
  M --> P[(PostgreSQL and pgvector)]
  PR -->|versions as plain numbers| P
  S[Synthetic generator] -->|COPY| P
  OB -->|counts stored results| P
```

| Path | Role |
| --- | --- |
| `backend/app/models.py` | Schema. Every business table has `org_id`. |
| `backend/app/schemas.py` | API contracts, mirrored in `frontend/src/lib/types.ts`. |
| `backend/app/services/` | Calculations. No HTTP code. |
| `backend/app/ai/` | Provider adapters, tools, answer checks, the assistant loop, agent definitions and the agent graph. |
| `backend/app/workflows/` | Workflow rules, data sources, steps, engine and templates. |
| `backend/app/integrations/` | Encryption, one class per service, connecting and testing. |
| `backend/app/api/` | Routes: check access, call a service. |
| `backend/app/seed/` | Data generator and loader. |
| `backend/app/ai/evals.py`, `evals.json` | The fixed test: questions, grading and comparison with earlier runs. |
| `frontend/src/components/dashboard/` | Command Center. |
| `frontend/src/components/workforce/` | Agent network, reports and agent settings. |
| `frontend/src/components/workflows/` | Canvas, step settings and run history. |
| `frontend/src/components/models/` | Test results, reasons and versions of a model. |
| `frontend/src/components/observatory/` | AI Observatory. |
| `frontend/src/proxy.ts` | Content security policy. |
| `frontend/src/components/ui/` | Design system. |
| `compose.yaml`, `deploy/` | The app on one server. |

## Decisions

**One ledger for all money figures.** `metrics.ledger` returns one row per day with sales, costs, ad spend and expenses. Headline figures, charts and the forecast all sum those rows. Tests check that charts and breakdowns add up to the headline.

**Missing history is reported.** A metric without enough data returns `null` and a reason, never zero or an estimate.

**"Today" is the last day of data.** Periods count back from the latest order, so the demo gives the same results whenever it is opened.

**Isolation has three layers.** Queries filter by the signed-in user's organization. Foreign keys also include `org_id`, so the database rejects a row that points at another organization's records. Each request also switches its transaction to a limited PostgreSQL role, `nexus_app`, which sees only the rows of the organization named for it. A query that forgets its filter then finds nothing that isn't its own. Sign-in, the scheduler, migrations and the seed command work across organizations, so they keep the full account.

**The audit log can only grow.** The limited role may add entries but not change or remove them. The database owner still can.

**Signing out ends the session.** The server stores the ended session until its token would have expired, so a copied token stops working too.

**Only the app's own scripts run.** Every page gets a random code, and the browser runs only scripts that carry it. Styles may be inline, because charts and animations set them.

**Same-origin API.** The browser only talks to Next.js, which forwards `/api`. The session cookie is HTTP-only and `SameSite=Lax`, so scripts can't read it and no CORS rules are needed.

**The question bar is not called AI.** It is a pattern matcher. If any part of a question is not understood, it declines instead of answering a different question.

**The forecast must beat a baseline.** On the demo data, last year's value adjusted for the last four weeks of growth beats both regressions, so that is what the app uses and shows. The four-week window was one of three tried on the same backtest, so its lead is slightly optimistic.

**The model chooses lookups; code decides access.** Tools are created for one user, with the organization and role already fixed, and all of them only read. Neither a model nor a document can pass in another organization or a higher role.

**Answers are checked after the model writes them.** Unknown source ids are removed. A fact or calculation without a source, or with a figure its sources don't contain, is relabelled "Not verified". This checks numbers, not meaning: a sentence can misread a source and still pass. Whole numbers under 2,100 are skipped, because most are years, dates or counts.

**Documents are untrusted.** Passages that look like instructions to an AI are flagged on upload and never sent to a model, though people still see them. The pattern list will miss some wordings. The lasting protection is that the assistant has no tool that changes anything, and answers are shown as plain text.

**Search runs locally.** Passages are about a paragraph long. PostgreSQL ranks them by embedding distance and by word match, and reciprocal rank fusion merges the two. Passages below a similarity of 0.25 are dropped, so an unrelated question usually returns nothing. Search is exact, with no vector index, which suits thousands of passages rather than millions.

**Two provider adapters, not a framework.** Claude gets its own adapter for structured output, caching and refusal fallback. OpenAI-compatible services and Ollama share the other, which asks for the final format in a separate call because many servers can't combine it with tools. Cost is shown only when the model's price is known.

**Demo visitors stay separate.** They share one account, so their conversations are tied to the browser session, and they never reach a paid model.

**An agent run is a LangGraph graph.** Its steps are plan, specialists in parallel, quality review, report, and governance. Every step is written to PostgreSQL as it happens, and the network view draws only those events. The app stores short summaries and tool names, never a model's private reasoning.

**Models are tested on the future, not on random rows.** The churn model learns from snapshots of past dates, each described only by what was known that day. Every training outcome is settled before the test period starts. Refunds are left out, because their dates aren't recorded and could leak the future. After testing, the model is refitted on all settled data.

**A model must earn its place.** Each one runs next to a simple rule and next to giving everyone the same chance. A new version goes into use only if the low end of its 95% lead over the rule is above zero and its probabilities beat the average. Otherwise it is stored as failed and the old version stays.

**The model in use is logistic regression.** Gradient boosting is trained for comparison and wasn't better on this data. Logistic regression gives exact reasons for each prediction. It is stored as plain numbers in PostgreSQL, so loading a model can't run code.

**Next-dollar returns are estimates, not experiments.** Weekly orders are compared with ad spend, using channels without ads as a stand-in for overall demand. The range comes from resampling four-week blocks. If it crosses $1, the app says it can't tell.

**Detectors are tested by planting problems.** No one labelled which past months were wrong, so changes of a known size are planted in a copy of the data. The limits were chosen with the same test.

**A scenario starts from the recorded year.** With nothing changed, it reproduces that year exactly. Demand, repeat buying and cost of goods vary as much as the records did. The responses to price and ad budget are assumptions, and the user can change them. The random seed is fixed, so a scenario always gives the same answer.

**Customer names stay out of the churn tool.** Agents get customer numbers, because a model provider doesn't need the names.

**Limits sit outside the model.** Each agent has a fixed tool list, and the toolbox refuses anything else, whatever the model asks for. Retries, tool rounds and token budgets are checked in code before each model call, so one call can overshoot its budget but the next one won't start.

**Agents propose, people act.** No agent has a tool that changes anything. A proposal must pass fixed policy, then the Governance agent, then an administrator. Anything but a clear yes from Governance is a no. Approving locks the request and carries the action out in the same transaction, so it can happen only once. Requests expire after 72 hours. Runs by viewers and demo visitors can't request actions.

**Results keep the access level of the person who asked.** A run started by an administrator may quote documents that an analyst can't read, so analysts don't see that run.

**Quality Assurance can only lower trust.** Findings it flags are relabelled "Not verified". It can't upgrade one.

**Research pages come from a list of sites.** An analyst adds an address, and the API fetches it only over HTTPS from an exact host on the list, checking every redirect. Agents search the saved copies and never open addresses themselves, so a page can't send them somewhere else.

**Runs use threads in the API process.** Two run at once and the rest wait. A restart marks unfinished runs as failed. Workflow runs work differently, as described next.

**PostgreSQL is the workflow queue.** Each run and step is a row. A worker claims a run by changing its status, so only one can take it, and after a restart a run continues from its last finished step. Redis is not needed for this. It is optional and only keeps the request limits. Run one API process: a second one would pick up the first one's unfinished runs when it starts. Leases that expire would lift that.

**A workflow's shape is checked before it can run.** Code rejects loops, unreachable steps and unknown settings. An action is refused unless the "yes" path of an approval is the only way into it, so no drawing can skip the person. Saving a change keeps the earlier version in its runs.

**A run starts once per key.** A schedule uses its planned time, a webhook its sender's key, and the button a random one. A repeated request returns the first run.

**An action is never repeated on doubt.** Each delivery is saved as "sending" before the call. If the answer is lost, it is marked "unclear", never sent again, and a person is told to check. This can leave a message unsent, but never sends one twice.

**The approval holds the final text.** Recipients, text, rows and the connected account are fixed when the request is made. If the account or its settings change before sending, the action is refused.

**Connected means tested.** A service is saved only after a real call with the key succeeds, and a failed later test changes its status. Keys are encrypted with a key from `.env` and never returned by the API. Google sign-in uses OAuth with a one-time state and PKCE, and asks only for the access each service needs.

**Outside data stays data.** Rows from services, webhooks and files that read like instructions are held back from a model. Outgoing webhooks go only to hosts on the server's list. Incoming ones need a signature and a recent timestamp.

**One bad row stops a CSV file.** The preview lists every problem with its line, and nothing is saved until the whole file is right.

**Saved time is the team's own estimate.** It is the minutes a person entered for a workflow times its finished runs. Without an entry, the Command Center shows none.

**Tests of the answers are graded by code, not by another model.** A figure has to be in a statement that passed the source check, within rounding. Document answers have to cite the right document. Questions about advice are asked too, but a person has to judge them, and they never enter the score.

**The expected answers come from outside the app.** `tests/truth.py` works them out in pandas from the generated records. A test compares them with the file the app uses.

**Failures of the fixed rules are kept on show.** Without a model, the app can't compare or rank, so it fails all 11 of those questions. They stay in the set because they are what a model should add.

**A test can't change anything.** It asks with a visitor's access. Its agent runs can't request approvals and are left out of the workspace's history and figures. If someone has imported data, the questions that depend on it are skipped, not failed.

**Embeddings send nothing out.** ONNX Runtime reports its use to Microsoft by default. The app turns that off before loading it.

## Phase plan

| Phase | Adds | Main design point |
| --- | --- | --- |
| 1. Platform (done) | Schema, dataset, metrics, dashboard, sign-in | |
| 2. Assistant and knowledge (done) | Claude, OpenAI-compatible and Ollama providers, document upload, search with citations | Models call the phase 1 services as tools. Documents are untrusted data. |
| 3. Workforce (done) | Nine agents in LangGraph, live network view, approvals, Market Research | Tool limits are enforced in code outside the model. |
| 4. Prediction and simulation (done) | Churn, lead scoring, segments, anomalies, Monte Carlo, plus Marketing, Sales and Financial Intelligence | Time-based validation against baselines, with versioned models. |
| 5. Automation (done) | Workflow builder, scheduling, connectors, CSV import | Steps that run once. External actions need an approval record. |
| 6. Trust and release (done, except a public copy) | AI Observatory, regression set, hardening, deployment | Unmeasurable quality gets a label, not a percentage. |

```mermaid
flowchart TB
  U[User question] --> O[Executive agent]
  O --> T1[Specialist agents]
  T1 --> TG{Tool gate: role, budget, approval}
  TG -->|read| SV[Phase 1 services and document search]
  TG -->|external action| AP[Approval Center]
  AP -->|approved, not expired| X[Integration]
  T1 --> QA[Quality agent]
  QA --> O
  O --> L[(Execution log)]
  L --> OB[AI Observatory]
```

The second diagram shows how a question to the agents is handled. All of it exists today.
