# Architecture

## Phases 1 and 2, as built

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
    C --> T[Read-only tools]
    T --> M
    T --> F
    T --> I
    T --> K
    F --> M
    I --> M
    Q --> M
  end
  C <-->|only if configured| L[Claude, OpenAI-compatible or Ollama]
  K --> E[Local embedding model]
  K --> P
  M --> P[(PostgreSQL and pgvector)]
  S[Synthetic generator] -->|COPY| P
```

| Path | Role |
| --- | --- |
| `backend/app/models.py` | Schema. Every business table has `org_id`. |
| `backend/app/schemas.py` | API contracts, mirrored in `frontend/src/lib/types.ts`. |
| `backend/app/services/` | Calculations. No HTTP code. |
| `backend/app/ai/` | Provider adapters, tools, answer checks and the assistant loop. |
| `backend/app/api/` | Routes: check access, call a service. |
| `backend/app/seed/` | Data generator and loader. |
| `frontend/src/components/dashboard/` | Command Center. |
| `frontend/src/components/ui/` | Design system. |

## Decisions

**One ledger for all money figures.** `metrics.ledger` returns one row per day with sales, costs, ad spend and expenses. Headline figures, charts and the forecast all sum those rows. Tests check that charts and breakdowns add up to the headline.

**Missing history is reported.** A metric without enough data returns `null` and a reason, never zero or an estimate.

**"Today" is the last day of data.** Periods count back from the latest order, so the demo gives the same results whenever it is opened.

**Isolation has two layers.** Queries filter by the signed-in user's organization. Foreign keys also include `org_id`, so the database rejects a row that points at another organization's records. Row-level security is planned for phase 6.

**Same-origin API.** The browser only talks to Next.js, which forwards `/api`. The session cookie is HTTP-only and `SameSite=Lax`, so scripts can't read it and no CORS rules are needed.

**The question bar is not called AI.** It is a pattern matcher. If any part of a question is not understood, it declines instead of answering a different question.

**The forecast must beat a baseline.** On the demo data, repeating last year's value beats the regression, so that is what the app uses and shows.

**The model chooses lookups; code decides access.** Tools are created for one user, with the organization and role already fixed, and all of them only read. Neither a model nor a document can pass in another organization or a higher role.

**Answers are checked after the model writes them.** Unknown source ids are removed. A fact or calculation without a source, or with a figure its sources don't contain, is relabelled "Not verified". This checks numbers, not meaning: a sentence can misread a source and still pass. Whole numbers under 2,100 are skipped, because most are years, dates or counts.

**Documents are untrusted.** Passages that look like instructions to an AI are flagged on upload and never sent to a model, though people still see them. The pattern list will miss some wordings. The lasting protection is that the assistant has no tool that changes anything, and answers are shown as plain text.

**Search runs locally.** Passages are about a paragraph long. PostgreSQL ranks them by embedding distance and by word match, and reciprocal rank fusion merges the two. Passages below a similarity of 0.25 are dropped, so an unrelated question usually returns nothing. Search is exact, with no vector index, which suits thousands of passages rather than millions.

**Two provider adapters, not a framework.** Claude gets its own adapter for structured output, caching and refusal fallback. OpenAI-compatible services and Ollama share the other, which asks for the final format in a separate call because many servers can't combine it with tools. Cost is shown only when the model's price is known.

**Demo visitors stay separate.** They share one account, so their conversations are tied to the browser session, and they never reach a paid model.

## Phase plan

| Phase | Adds | Main design point |
| --- | --- | --- |
| 1. Platform (done) | Schema, dataset, metrics, dashboard, sign-in | |
| 2. Assistant and knowledge (done) | Claude, OpenAI-compatible and Ollama providers, document upload, search with citations | Models call the phase 1 services as tools. Documents are untrusted data. |
| 3. Workforce | Nine agents in LangGraph, live network view, approvals, Market Research | Tool limits are enforced in code outside the model. |
| 4. Prediction and simulation | Churn, lead scoring, segments, anomalies, Monte Carlo, plus Marketing, Sales and Financial Intelligence | Time-based validation against baselines, with versioned models. |
| 5. Automation | Workflow builder, scheduling, connectors | Idempotent steps. External actions need an approval record. Adds Redis. |
| 6. Trust and release | AI Observatory, regression set, hardening, deployment | Unmeasurable quality gets a label, not a percentage. |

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

The second diagram is the target for phases 3 to 6. Only the services at its center exist today.
