# Niyukti

[![ci](https://github.com/lakshaysharmaug22-crypto/niyukti/actions/workflows/ci.yml/badge.svg)](https://github.com/lakshaysharmaug22-crypto/niyukti/actions/workflows/ci.yml)

*Niyukti (नियुक्ति) means a posting: being sent somewhere to do a job.*

Most AI pilots work in the demo and stall at the customer. The database has columns nobody can explain, the policy PDF was overruled by an email, and the staff have no reason to trust the thing yet. Niyukti is an operations agent built for that part. It studies a company's systems, asks about what it cannot work out, works silently beside the staff, and is allowed to act alone only on the kinds of case where it has proved itself.

I am deploying it at three simulated companies with nothing in common, to measure how much has to be rebuilt each time.

> **Status.** The three companies, the case format and the locked exams are done. The agent is next. No model has been scored yet, so there are no accuracy numbers here.

## The three companies

All of them are invented. Each has an exceptions desk: the people who handle orders, deliveries and claims that went wrong.

| | Work | What you get on day one |
|---|---|---|
| **Devdar Pharma Distribution** | Short deliveries, expiry returns, licence holds | A legacy ERP database, a hand-kept Excel price list, two versions of the returns policy |
| **Konkan Coldline Logistics** | Temperature claims, waiting charges, missing proof of delivery | A SOAP service, raw sensor logs, one PDF, and a mailbox with circulars that overrule it |
| **Thar Sunworks** | Warranty claims, spare parts, repeat visits | A paged, rate-limited JSON API, a shared stock sheet, supplier emails |

Thar is the unseen company. No model is trained or tuned on it, and the code refuses to generate training data for it.

## What makes it hard

Each company has twelve planted traps, the sort of thing a new hire finds out the hard way. A few of them:

- The sensor logs are in UTC, the shipment service is in local time, and neither says so. Read them together naively and a good claim looks false.
- One sensor model reports Fahrenheit.
- Customer status `7` is used in the database and missing from its code table.
- Shortage claims use the policy in force on the delivery date. Expiry returns use the one in force on the request date.
- A supplier recall that overrides the warranty exists only in an email.
- Stock is typed as `8 (6 res.)`.

The full lists, with the question worth asking and the customer's answer, are in [`niyukti/companies/*/traps.yaml`](niyukti/companies). The agent will be scored on how many it asks about instead of guessing.

## How a case works

```mermaid
flowchart LR
    S[Scenario<br/>known outcome] --> R[Records written into<br/>the company's systems]
    S --> M[Customer message<br/>English or Hinglish]
    S --> K[Answer key]
    R --> V{Independent solver}
    M --> V
    V -->|must match| K
    M --> A[Agent sees this]
    R --> A
    K --> G[Marker sees this]
    A -->|decision + action| G
```

A case is what the agent sees, and an answer is what the marker sees. They are stored in separate files. An answer counts only if the decision **and** the full action match: right tool, right record, right amount to the paisa. See [`contracts/`](contracts) for the schemas. This one looks simple, but the delivery fell after 1 November, so the 48-hour limit applies instead of 72 and the right answer is to escalate.

```json
{
  "case_id": "A-EX-SD-0008",
  "company": "devdar",
  "task_type": "short_delivery",
  "received_at": "2026-11-05T00:37:00",
  "channel": "portal",
  "sender": "Metro Life Drug House Pauri",
  "language": "en",
  "request": "Sir, There is a difference between bill DP-80013 and actual goods. Metrofin 500 is short, 54 strips. Let me know if you need anything else."
}
```

## Can the answers be trusted?

A generator that marks its own homework proves nothing, so every answer is worked out twice. `solve.py` in each company knows nothing about how the data was made. It queries the database, calls the SOAP service, reads the limits out of the PDF text and the changes out of the mailbox, then decides. The build fails if it disagrees with the key on any case.

- **5,520 cases, 0 disagreements** between key and solver.
- Tests also break the data on purpose (swap day and month in the gate log, delete the circulars, shift the clock) and confirm the answers change.
- The exam shares no reference number and no message with training data. About 40% of exam cases use wording that appears nowhere else.
- Giving the same reply to every case scores between 9% and 33%, depending on the task.

| Split | Devdar | Konkan | Thar | Use |
|---|---|---|---|---|
| train | 1,500 | 1,500 | none | Training for Abhyas, a small model that will do this job |
| dev | 60 | 60 | none | Prompts and thresholds |
| rollout | 600 | 600 | 600 | The stream an agent works through as it earns trust |
| exam | 150 | 150 | 300 | Locked, scored only to report a result |

All ten splits are fingerprinted in [`exams/LOCK.json`](exams/LOCK.json). CI rebuilds everything from scratch on Python 3.11 and 3.13 and fails if one character differs.

## Run it

```bash
pip install -e '.[dev]'
niyukti build      # create all three companies in data/, a few seconds
niyukti check      # solve every case a second time and verify the lock
niyukti serve      # Konkan's SOAP service and Thar's API on :8080
pytest -q
```

## Limits

- The companies are simulated. The messiness is modelled on real systems, but no real customer data is used and results will not carry over one to one.
- Messages come from hand-written templates, so they are less varied than a real inbox.
- Every case has one right answer under the written policy. Real desks have some that do not.

## Next

1. Discovery: map each company's systems and score the questions asked
2. Tools over MCP, with permissions, dry runs and an audit log
3. The agent, scored with a live open model
4. Levels of trust, from Observe to Act alone, and a console to watch it

## Author

**Lakshay Sharma** · [GitHub](https://github.com/lakshaysharmaug22-crypto) · MIT licence
