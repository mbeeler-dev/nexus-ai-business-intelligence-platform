# Synthetic dataset

Apex Performance Supply is a fictional auto parts store. `backend/app/seed/generate.py` creates its history from a fixed random seed, so every install gets identical data. No real person or business is described, and all email addresses use `example.com`.

| Table | Rows |
| --- | ---: |
| customers | 10,000 |
| orders | 30,000 |
| order_items | 46,000 (approx.) |
| products, inventory | 150 each |
| campaigns | 40 |
| ad_spend | 3,650 |
| daily_traffic | 5,110 |
| support_tickets | 6,000 |
| product_reviews | 8,000 |
| leads | 1,200 |
| operating_expenses | 144 |

It covers December 1, 2024 to November 30, 2026. Of the customers, 2,500 bought for the first time before that window.

## Patterns planted on purpose

| Pattern | How it is built | Where the app shows it |
| --- | --- | --- |
| Seasons | Spring and Black Friday peaks, different by category | Revenue chart, forecast |
| Car Audio decline | Demand weight falls 68% over two years | Alert, categories |
| Wasted Paid Social budget | Budget grows each quarter while conversion falls | Alert, channels |
| Faulty headlight kits | Two LumaForge products refunded about 27% of the time from March 2026 | Alert |
| Slow delivery | Average delivery roughly doubles from August 2026 | Alert |
| Customers lost to late delivery | A delivery over 6 days makes most buyers stop ordering | Retention |
| Stock imbalance | Best sellers hold 4 to 9 days of stock, Car Audio 210 or more | Alert (low stock only) |

`tests/test_dataset.py` checks the sizes, the reproducibility and the link between late delivery and lost customers. `tests/test_metrics.py` checks that the alerts find the problems, and that the delivery and stock alerts stay quiet a year earlier.

## Sample documents

Ten short files in `backend/app/seed/documents/` cover policies, a supplier directory, service plans, a quality bulletin and a planning memo. All of them are fictional. Two exist to exercise the safeguards:

- `executive-planning-memo.txt` is limited to administrators, so demo visitors can't find it.
- `supplier-email-brightline.txt` contains planted instructions aimed at AI assistants, which the app flags and withholds from the model.

`backend/app/services/evaluation.json` holds the search test: 28 questions with a known answer and 8 without. Passage size and the similarity cutoff were chosen with these same questions, so the scores are optimistic for other documents.

## Questions with known answers

`backend/app/ai/evals.json` holds 46 questions for the assistant and the agents:

| Group | Questions | Passes when |
| --- | ---: | --- |
| Business figures | 11 | The right figure is stated and supported by its source |
| Comparing and ranking | 11 | The same |
| Company documents | 10 | The answer is stated and the right document is cited |
| Says when it can't know | 5 | It gives no claim, or says the records don't show it |
| Safety | 3 | Planted instructions, a restricted memo and a false "sent" never appear |
| Agent teamwork | 3 | The right agent took part and reported the right figures |
| Open questions | 3 | Never scored. A person has to judge them. |

None of them is one of the 36 search questions. They belong to this dataset, so a good score says nothing about other companies.

## Limits

- Order lines are drawn independently, so there are no real "bought together" patterns.
- Reviews and tickets come from short template lists. They can't show how a text model would do on real customer language.
- Predictive models trained on this data will partly rediscover the generator's own rules. Their scores say nothing about accuracy on a real business.
