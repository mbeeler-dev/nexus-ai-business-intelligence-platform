# Case study: NEXUS AI

## The problem

Business owners keep sales, costs, customers and policies in different places. An AI assistant on top can sound sure and still be wrong. NEXUS AI starts from the opposite end: calculations come first, and AI may only explain and propose.

## What it does

NEXUS AI computes company performance, answers questions with sources, and lets nine agents investigate a goal together. It predicts churn and lead results, simulates decisions and runs workflows. Anything that leaves the system waits for a person's approval. The demo company and all its data are synthetic.

## Main decisions

| Question | Choice | Why |
| --- | --- | --- |
| How do you stop made-up figures? | The model picks lookups, and code checks each figure against its cited source | A prompt can ask for honesty. Code can check it. |
| How do you let agents act safely? | No agent has a tool that changes anything. They propose, and a person approves the exact text | A planted instruction in a document can't send an email |
| How do you keep customers apart? | Query filters, database keys, and PostgreSQL row security | One forgotten filter should not leak data |
| How do you know a model is good enough? | It must beat a simple rule on later records, or it isn't used | A score alone doesn't show if the model adds anything |
| How do you know an answer is right? | 46 questions with answers worked out separately | A change that breaks an answer is seen before release |
| What if quality can't be measured? | Say so | An invented percentage is worse than none |

## Measured results

All on the synthetic demo company. [PROJECT_STATUS.md](../PROJECT_STATUS.md) has the details and ranges.

- **Answers without a model:** 28 of 43 scored questions right. It gets 10 of 11 figures and 10 of 10 document questions, but 0 of 11 that need comparing or ranking. That gap is the case for adding a model.
- **Forecast:** 17.1% error over 12 weeks, against 19.5% for repeating last year.
- **Churn model:** AUC 0.690 on later records, against 0.637 for a simple rule. Lead conversion: 0.722 against 0.642.
- **Search:** the right passage came first for 79% of test questions and was in the top five for all of them. The settings were tuned on those questions.
- **Speed:** the slowest dashboard request went from 110 to 54 ms after one query was rewritten.

## What testing found

- ONNX Runtime, the library that runs the search model, sends usage data to Microsoft by default. It showed up in a container log, and the app now turns it off.
- Signing out used to clear only the browser's cookie, so a copied token kept working for up to 8 hours. Now it stops at once.
- The anomaly detector and forecast were compared with simple rules from the start. A learned forecast lost, so a plain one is used.

## What is not proven

- No real AI model has answered yet. The live mode was tested with simulated replies, so its quality and cost are unknown.
- No real service account has been connected.
- There is no public copy, and setup has not been run on a Mac.
- Scores on synthetic data say nothing about a real business.

## Next

Run the fixed test on two or three real models and compare quality, speed and cost. The page for that is already built.
