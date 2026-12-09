# n8n Automation Hub — five systems, one workflow, an LLM deciding

One n8n workflow picks up inbound records from a spreadsheet and moves them
through a CRM, a payment processor, email and Slack. An LLM decides what each
record actually needs. Every run is logged, every external call retries, and
anything involving money above a threshold is taken away from the automation
and handed to a person.

The whole thing runs on your machine with `make up`. No HubSpot sandbox, no
Stripe account, no Slack app, no Google service account, no API keys.

```
  intake sheet            ┌──────────── LLM triage ────────────┐
  ┌──────────────┐        │  route · priority · owner · reason │
  │ ORD-4412  ●  │        │  then: POLICY OVERRIDE             │
  │ ORD-4413  ●  │───────▶└─────────────────┬──────────────────┘
  │ ORD-4414  ●  │                          │
  │ ORD-4415  ●  │           ┌──────────────┼──────────────┬─────────────┐
  │ ORD-4416  ●  │           ▼              ▼              ▼             ▼
  │ ORD-4417  ●  │       invoice         refund      human_review     reject
  └──────────────┘           │              │              │             │
                      CRM contact      refund via     CRM task       mark row,
                      CRM deal         processor      Slack @owner    no reply
                      payment link     email          (no money
                      email + Slack    Slack #finance  moves)
                             │              │              │             │
                             └──────────────┴──────┬───────┴─────────────┘
                                                   ▼
                                       write status back to the sheet
                                       write one row to the run log
```

---

## What makes this different from a demo workflow

**The model proposes, policy decides.** The triage service returns a route. It
then passes through `enforce_policy()`, which overrides it on hard limits:

| Rule | Why |
|---|---|
| refund > $500 → `human_review` | An LLM should never be the last approval on money leaving the business |
| invoice > $25,000 → `human_review` | Large deals get a person, always |
| confidence < 0.60 → `human_review` | A hedging classifier is a classifier that should ask |

Those thresholds live in code, not in the prompt. A threshold in a prompt is a
suggestion. Row `ORD-4417` in the seed data is a $15,750 refund request — the
classifier correctly reads it as a refund, and policy still sends it to a human
with the override written on the Slack message and the CRM task. **That path is
the one worth watching.**

**Retries, then a failure path that does not lose the record.** The payment
nodes retry three times with a two-second backoff on 5xx. If all three fail,
the node's *error output* fires instead of the workflow dying: Slack
`#alerts` gets told, and the sheet row is marked `failed` rather than
`invoiced`, so the next run picks it up again. Nothing is charged and no email
goes out. `make break-payments-hard` triggers exactly this, on demand.

**A separate error workflow.** `02-failure-alerts.json` is wired as the error
workflow for `01`. Anything that escapes the node-level handling — a malformed
payload, the CRM going away mid-run — flattens n8n's nested error object into
the three things an on-call person needs and sends it to Slack, email and the
run log.

**An audit log, not just execution traces.** Every branch converges on one
`POST /runs` with record id, route, outcome, attempt count, duration and the
reason. "Did ORD-4414 get handled, and why that way" is a single query, not an
archaeology expedition through n8n's execution list.

**Nothing is silently dropped.** The `Route` switch has a fifth, named
fallback output. If the classifier is upgraded and starts returning a route
this workflow does not handle, that record raises an alert and is left
untouched.

---

## Run it

```bash
cp .env.example .env
make up          # builds, starts, imports the workflows, registers the webhook
make run         # one pass over the intake sheet
open http://localhost:8080
```

| | |
|---|---|
| **Live view** — every system at once | <http://localhost:8080> |
| n8n editor | <http://localhost:5678> |
| Inbox (Mailpit, real SMTP) | <http://localhost:8025> |
| Mock stack API docs | <http://localhost:8080/docs> |

The live view at `:8080` is the one to watch while a run happens. It polls
every two seconds and shows the intake sheet, the Slack channels, the CRM, the
payment links and refunds, the sent mail and the run log side by side.

### Useful targets

```bash
make run                  # trigger a pass
make reset                # back to the seed state (between takes)
make break-payments       # next 3 payment calls fail → retries recover
make break-payments-hard  # next 6 fail → retries exhausted → alert + parked row
make inject               # drop a new record into the sheet mid-demo
make stats                # run log summary
make sheet                # the sheet as the workflow left it
make test                 # 21 tests on the mock stack
```

### With and without an API key

By default the triage service uses a deterministic rule engine: free, instant,
and repeatable, which is what you want for a demo you are recording. Set
`ANTHROPIC_API_KEY` in `.env` and restart — Claude classifies instead and
returns the same JSON contract. `GET /health` reports which is live, and so
does the badge in the top right of the live view.

The policy layer and the thresholds apply identically either way. That is the
point of putting them after the classifier instead of inside it.

---

## The seed data

Six rows, each one a different branch, so a single run exercises every path:

| Row | Record | Amount | What it is | Where it goes |
|---|---|---|---|---|
| 2 | ORD-4412 | $2,480 | Clean approved order | `invoice` — contact, deal, payment link, email, Slack |
| 3 | ORD-4413 | $410 | Small refund after a late delivery | `refund` — auto-approved, under the ceiling |
| 4 | ORD-4414 | $61,500 | Large signed order, quarter-end deadline | `human_review` — **over the invoice ceiling** |
| 5 | ORD-4415 | $0 | Phishing | `reject` — marked, no reply sent |
| 6 | ORD-4416 | $890 | Maintenance renewal | `invoice` |
| 7 | ORD-4417 | $15,750 | Angry repeat double-charge complaint | `human_review` p1 — **over the refund ceiling** |

Two of six go to a human. That ratio is deliberate: an automation that routes
everything automatically is one nobody will approve.

---

## Architecture

```
  ┌─────────────────────────────┐
  │ n8n  :5678                  │   01 · Record router (27 nodes)
  │                             │   02 · Failure alerts (error workflow)
  │  schedule (prod, disabled)  │
  │  webhook  (demo trigger)    │
  └──────────────┬──────────────┘
                 │ plain HTTP Request nodes — no stored credentials
                 ▼
  ┌─────────────────────────────────────────────────────────────┐
  │ mock-stack  :8080   FastAPI                                 │
  │                                                             │
  │  /sheets/*       Google Sheets-shaped record source          │
  │  /crm/v3/*       HubSpot-shaped CRM (contacts/deals/tasks)   │
  │  /payments/v1/*  Stripe-shaped processor — can be failed     │
  │  /slack/*        incoming webhook + readable channel feed    │
  │  /email/send     JSON → SMTP ───────────────┐                │
  │  /triage         Claude or rules + policy   │                │
  │  /runs           the audit log              │                │
  │  /admin/chaos    inject failures            │                │
  │  /               the live view              │                │
  └─────────────────────────────────────────────┼────────────────┘
                                                ▼
                                    ┌──────────────────────┐
                                    │ Mailpit  :8025       │
                                    │ real SMTP, real UI   │
                                    └──────────────────────┘
```

### Why mocks instead of real accounts

Every mock speaks the real vendor's shape — HubSpot's `/crm/v3/objects/...`
with its `{"properties": {...}}` envelope, Stripe's `/v1/payment_links`, a
Slack incoming webhook. So the n8n nodes are ordinary HTTP Request nodes, and
production is a base URL and an auth header away. Nothing about the workflow's
structure is a demo shortcut.

It also means this repo runs for anyone who clones it, forever, with no
credentials to leak and no sandbox to expire.

### Going to production

The honest list of what changes:

1. Swap the mock base URLs for the real ones and move the HTTP Request nodes
   onto n8n credentials (or the native HubSpot / Slack / Gmail nodes).
2. Replace the webhook trigger with the schedule trigger that is already in
   the workflow, disabled.
3. Add idempotency: today the sheet's `status` column is the lock. With a real
   CRM, key on an external id so a replay cannot create a second deal.
4. Move triage behind a queue if volume justifies it — the current design calls
   it once per record, synchronously.
5. Keep the policy thresholds in config, and keep them *after* the classifier.

---

## Tests

```bash
make test
```

21 tests, the useful ones being:

- every seed row routes exactly as the README table says
- a refund pushed over the ceiling is taken away from the classifier
- a small refund stays automatic
- a low-confidence decision goes to a human even when the route looks fine
- a rejection is not second-guessed by the confidence floor
- injected payment failures return 503 and then recover
- the run log counts retries correctly
- contact upsert is idempotent on email, case-insensitively

## Stack

n8n 1.74 · FastAPI · Python 3.12 · Mailpit · Anthropic SDK (optional) ·
Docker Compose

## Recording the demo

`DEMO.md` has the full walkthrough, including the two beats that land: the
$15,750 refund being taken away from the automation, and `make
break-payments-hard` producing a retry storm and a parked record instead of a
silent half-finished run.

## Licence

MIT — see `LICENSE`.
