# Architecture

## Phase 1, as built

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
    F --> M
    I --> M
    Q --> M
  end
  M --> P[(PostgreSQL)]
  S[Synthetic generator] -->|COPY| P
```

| Path | Role |
| --- | --- |
| `backend/app/models.py` | Schema. Every business table has `org_id`. |
| `backend/app/schemas.py` | API contracts, mirrored in `frontend/src/lib/types.ts`. |
| `backend/app/services/` | Calculations. No HTTP code. |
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

## Phase plan

| Phase | Adds | Main design point |
| --- | --- | --- |
| 1. Platform (done) | Schema, dataset, metrics, dashboard, sign-in | |
| 2. Assistant and knowledge | Claude, OpenAI-compatible and Ollama providers, document upload, search with citations | Models call the phase 1 services as tools. Documents are untrusted data. Adds pgvector. |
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

The second diagram is the target for phases 2 to 6. None of it exists yet.
