# Niyukti

[![ci](https://github.com/lakshaysharmaug22-crypto/niyukti/actions/workflows/ci.yml/badge.svg)](https://github.com/lakshaysharmaug22-crypto/niyukti/actions/workflows/ci.yml)

*Niyukti (नियुक्ति) means a posting: being sent somewhere to do a job.*

Most AI pilots work in the demo and stall at the customer. The database has columns nobody can explain, the policy PDF was overruled by an email, and the staff have no reason to trust the thing yet. Niyukti is an operations agent built for that part. It studies a company's systems, asks about what it cannot work out, works silently beside the staff, and is allowed to act alone only on the kinds of case where it has proved itself.

I am deploying it at three simulated companies with nothing in common, to measure how much has to be rebuilt each time.

**[Open the live console](https://lakshaysharmaug22-crypto.github.io/niyukti/)** and approve a case yourself.

[![A case being settled: the message, the records it leads to, the policy in force that day, the sums, the decision, and a person saying yes](docs/console.gif)](https://lakshaysharmaug22-crypto.github.io/niyukti/)

> **Status.** Done: the three companies, the locked exams, the first look at a new customer, the permission gate, the agent with its document search, and the promotion rule with its console. Next: scoring it with live open models. Until then there are no accuracy numbers for a model here, and every figure below says what it measures. The case above was read by a stand-in, not a model.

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

## Day one: look, change nothing, ask

`niyukti discover devdar` opens the systems read-only, works out what each field means and how the tables join, then writes the questions a careful new hire would bring to the first meeting. A few it asks Devdar:

> What does CUSTMST.stat_cd = 7 mean, and what should I do when I see it? *20 rows use it, but the code table only says 1 is ACTIVE, 2 is DORMANT.*
>
> In GATELOG.dlv_ts, is 01-09-2026 day first or month first? *My guess: day first, because some values start above 12.*

The customer answers only what is asked. A trap the agent never raises stays a trap. The full list with answers is in [`docs/discovery-devdar.md`](docs/discovery-devdar.md).

This version is plain rules with no model. I wrote the rules while looking at Devdar, so the only fair test is the other two companies, run with the same code:

| | Traps raised as a question |
|---|---|
| Devdar, which the rules were written for | 12 of 12 |
| Konkan, never adjusted for | 2 of 12 |
| Thar, never adjusted for | 2 of 12 |

The last two were marked by hand, giving the benefit of the doubt. It matches 60 of Devdar's 61 fields, and on Konkan it is fairly sure a lorry receipt number is a licence number. Rules like these do not travel. That is the baseline the model has to beat.

## No write without permission

The model says what it would like to do. The gate decides whether it happens, and never sees the model's reasoning, so no wording in a customer's message can talk it round.

```mermaid
flowchart LR
    A[Agent] -->|MCP over HTTP<br/>15-minute token| G{Gate}
    G -->|Observe| N[Noted only]
    G -->|Suggest| S[Shown to staff]
    G -->|Act with approval| P[Waits for a person]
    P -->|yes, to these exact values| W[(Working copy<br/>of the ERP)]
    G -->|Act alone| W
    G --> L[(Append-only log)]
```

- **Trust is earned per kind of case.** Every agent starts at Observe, and being good at short deliveries earns nothing on licence holds.
- **A yes covers what was shown.** The stored values are carried out, not whatever the agent sends next. Nobody approves their own proposal, and no account may both act and approve.
- **Some things are never allowed**, even for an agent that acts alone: crediting more than was billed, lifting a credit hold, using a tool on the wrong kind of case.
- **Once means once.** Repeats, twelve requests at the same moment and a crash half-way all end in one change. The tests cut the power on both sides of the write.
- **The log shows tampering.** Each entry carries a fingerprint of the one before it, and refusals are recorded too.
- **It does not get in the way.** All 150 correct actions in Devdar's exam pass.

## The agent: a model reads, code checks, the gate decides

```mermaid
flowchart LR
    R[Read<br/>the message] --> L[Look up<br/>every record]
    L --> V[Find the rules<br/>in force that day]
    V --> S[List the sums]
    S --> D[Decide,<br/>clause by clause]
    D --> C{Check}
    C -->|made-up detail| D
    C -->|three bad tries| H[A person<br/>takes over]
    C -->|ok| G[Gate]
    G -->|needs approval| P[Saved, waiting<br/>for a person]
    P --> G
```

The model does four small jobs: read the message, pick the date that settles the policy version, list the sums, and decide. Everything that has one right answer is done in code.

- **It follows the trail by itself.** Each tool says what its inputs are, and discovery knows which columns hold the same thing. So message leads to invoice, invoice to batch, batch to expiry date, with no model call and no code written for this customer.
- **It uses what the customer told it.** Status 7 reaches the model as "the account is under dispute", because the question was asked in the first days. Skip the questions and it is just a 7.
- **The model writes the sum, a calculator works it out.** Every figure must already be in the message, a record or a rule. An amount misremembered by 25 paise is sent back.
- **Quotes are checked word for word** against the clause it says decided the case.
- **A case can wait.** State is saved in Postgres after each step. The tests stop the process while a case waits for approval, start a new one, and finish it without asking the model anything twice.

### Is the pipeline good enough for a model to succeed?

Before blaming a model, I tested everything around it with a *perfect reader*: a stand-in that never misreads, but sees only what the prompt contains. It gets **all 150** of Devdar's exam cases right, so nothing a decision needs is lost on the way. Any miss a real model makes is its own.

That test also exposed a gap in my own data. No regular case was delivered under the old policy and reported under the new one, so "just use today's policy" was never punished. I added 40 cases that cross that date and left the exam untouched. The perfect reader gets **40 of 40**. The shortcut gets **10 of 40**.

### Finding the rule

The usual recipe, handing the model the five best-matching passages, does badly here. The policies say *stop at the first check that decides the case*, and nobody can follow that from loose passages. So the agent uses search to find the right documents, then reads those whole.

| Share of exam cases where the agent sees the clause that decides | Devdar | Konkan | Thar |
|---|---|---|---|
| Top 5 passages for the customer's message | 27% | 31% | 21% |
| Top 5 passages for the kind of case | 44% | 42% | 50% |
| **Find the documents, then read them whole** | **100%** | **90%** | **97%** |

It costs 231 to 439 words of reading instead of about 70. These are keyword-search numbers. Search by meaning (pgvector) is built and joined to it, and has not been measured yet. The misses at Konkan and Thar are rules that exist only in an email.

## Earning the right to act alone

The obvious rule is to promote the agent once its score passes a bar, say 90%. That rule is easy to fool. An agent that is really right 85% of the time will have a lucky run sooner or later, and one lucky run is all it needs.

So the agent is judged on what its score *proves*: the low end of the 95% range. It is looked at only after 40, 80 and 120 marked cases, because looking after every case is another way of waiting for luck. The bars are 75%, 80% and 90%, and the last step also needs a person's signature.

This is the chance that an agent is acting alone within its first 200 cases. It is worked out exactly, not simulated:

| The agent is really right | 85% | 90% | 95% | 97% | 99% |
|---|---|---|---|---|---|
| Going by the score so far | 14% | 69% | 100% | 100% | 100% |
| **Going by what is proven** | **0%** | **2%** | **44%** | **85%** | **100%** |

The price is patience: a good agent waits longer. Trust is also lost faster than it is earned. Four wrong in the last twenty costs a level. A serious mistake while acting alone sends it back to Suggest, and at any other level the count starts again. An agent that acts alone still has one case in five looked at, chosen by case number so that nobody can pick.

Staff make mistakes too. In a 600-case trial where the staff are wrong 4% of the time, marking the agent against their answers would count 27 mistakes. It made 11. So a reviewer settles every disagreement, and the mark goes by that.

## The console

```bash
cd web && npm ci && npm run build && cd ..
niyukti console --model qwen3.5:4b     # a live agent on http://127.0.0.1:8080
```

- **A case, live.** The message leads to records, records to the policy version, and the lines show which record each figure came from. When a case needs approval, you are the one who gives it.
- **Service book.** Every case of the trial as a tick, every promotion with its reason, and a slider that asks how often the rule would trust the wrong agent.
- **The log.** Your browser checks the fingerprints itself. Change one entry and it points to it.
- **First days.** What the agent asked before it touched a case.

The [public page](https://lakshaysharmaug22-crypto.github.io/niyukti/) has no server behind it, so the same screens play a recording. The page says whether a model or a stand-in did the reading.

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

- **5,560 cases, 0 disagreements** between key and solver.
- Tests also break the data on purpose (swap day and month in the gate log, delete the circulars, shift the clock) and confirm the answers change.
- The exam shares no reference number and no message with training data. About 40% of exam cases use wording that appears nowhere else.
- Giving the same reply to every case scores between 9% and 33%, depending on the task.

| Split | Devdar | Konkan | Thar | Use |
|---|---|---|---|---|
| train | 1,500 | 1,500 | none | Training for Abhyas, a small model that will do this job |
| dev | 60 | 60 | none | Prompts and thresholds |
| rollout | 600 | 600 | 600 | The stream an agent works through as it earns trust |
| exam | 150 | 150 | 300 | Locked, scored only to report a result |

All ten splits, and the 40 crossing cases, are fingerprinted in [`exams/LOCK.json`](exams/LOCK.json). CI rebuilds everything from scratch on Python 3.11 and 3.13 and fails if one character differs.

## Run it

```bash
pip install -e '.[dev]'
niyukti build      # create all three companies in data/, a few seconds
niyukti check      # solve every case a second time and verify the lock
niyukti discover   # map Devdar and list the questions
niyukti search     # how often search finds the clause that decides
niyukti desk       # Devdar's tools behind the gate, over MCP
niyukti serve      # Konkan's SOAP service and Thar's API on :8080
pytest -q
```

With a model running, such as `ollama run qwen3.5:4b`:

```bash
niyukti work --model qwen3.5:4b                  # one case, step by step
niyukti score --model qwen3.5:4b --split dev     # 60 practice cases, marked
niyukti score --model qwen3.5:4b --plain         # the same cases with a simple tool loop, to compare
```

Any address that speaks OpenAI's API works too: set `NIYUKTI_MODEL_URL`. Postgres with pgvector is started for you, or set `DATABASE_URL` to use your own. Set `OTEL_EXPORTER_OTLP_ENDPOINT` to send traces to Langfuse or another viewer.

## Limits

- The companies are simulated. The messiness is modelled on real systems, but no real customer data is used and results will not carry over one to one.
- Messages come from hand-written templates, so they are less varied than a real inbox.
- Every case has one right answer under the written policy. Real desks have some that do not.
- The people in the 600-case trial are simulated. Staff are wrong 4% of the time, and the reviewer never is.
- The checks can tell that a decision is made up. They cannot tell that it is wrong.
- Devdar's rules fit on two pages, so reading them whole is cheap. At a customer with thick manuals the agent would read whole sections instead.
- Only Devdar has tools behind the gate so far, so the agent works only there. The sign-in service is a small stand-in for a customer's own identity provider.

## Next

1. Live scores: three open models, against a simple tool loop on the same cases
2. Konkan and Thar, and five things going wrong on purpose
3. Abhyas: a small model trained for this job, tried at the company it has never seen

## Author

**Lakshay Sharma** · [GitHub](https://github.com/lakshaysharmaug22-crypto) · MIT licence
