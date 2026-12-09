# Demo script — n8n Automation Hub

**Target length: 2:45.**

The thing to film is the **live view at :8080**, not the n8n canvas. The canvas
is for the one shot that proves it is a real workflow; the live view is what
makes the result legible.

---

## Before you hit record

```bash
cd 02-n8n-automation-hub
cp .env.example .env
make up          # builds, imports the workflows, registers the webhook
make reset       # seed state
```

Window layout — do this before recording, it is most of the production value:

- **Left 60%**: browser on <http://localhost:8080> (the live view)
- **Right 40%**: terminal, cwd in the project, ready to type `make run`

Have two more tabs behind the live view:
- <http://localhost:5678> — n8n, with **01 · Record router** open on the canvas
- <http://localhost:8025> — Mailpit

Check the live view shows **6 rows, all `new`** and every panel empty. If not,
`make reset`.

---

## Shot list

### 0:00–0:15 — what you are looking at
Open on the live view, six rows in the sheet, everything else empty.

> "Six inbound records in a spreadsheet. A CRM, a payment processor, email and
> Slack, all empty. One n8n workflow is going to move all six through, and an
> LLM decides what each one needs. Everything on this screen is live."

### 0:15–0:45 — run it
Type `make run` in the terminal. Hit enter. Go quiet and let it work.

The sheet statuses flip one by one. Slack fills. CRM, payments and email fill.
The run log fills. Takes 10–20 seconds.

> "That's all six. Two invoiced, one refunded automatically, two sent to a
> human, one rejected as spam."

Point at the stat tiles.

### 0:45–1:25 — **the part that matters**
Point at row **ORD-4417** — the $15,750 one, now `needs_review`.

> "This one is the reason anyone would let this near their payment processor.
> It's an angry customer, double charged, asking for fifteen thousand seven
> hundred and fifty dollars back. The classifier read it correctly — it *is* a
> refund request."

Scroll the Slack panel to its message.

> "And it did not refund it. There's a policy layer after the classifier:
> refunds over five hundred dollars go to a human, full stop. Look at the Slack
> message — it says why, it names the override, and it says *no money has
> moved*."

Point at the CRM panel, the review task.

> "There's a P1 task in the CRM for finance with the customer's own words in
> it. Same thing happened to the sixty-one-thousand-dollar order — over the
> invoice ceiling, so a person signs that off.
>
> Those thresholds are in code, not in the prompt. A threshold in a prompt is a
> suggestion. This is the difference between a demo and something a business
> will actually switch on."

### 1:25–1:50 — retries and a failure that doesn't lose the record
```bash
make reset
make break-payments-hard
make run
```

> "Now I'm going to break the payment provider. Six calls in a row will fail
> with a 503."

Let it run. A row goes `failed`, `#alerts` lights up red.

> "It retried three times with a backoff, gave up, and then — this is the bit —
> it did not die and it did not half-finish. The row is marked `failed`, not
> `invoiced`, so the next run picks it up again. No charge, no email to the
> customer, and a red alert in Slack naming the record and the error."

Point at the run log entry showing the failed outcome.

> "One row in the run log per record, with the outcome and the attempt count.
> 'What happened last night' is one query, not an archaeology dig through
> execution traces."

### 1:50–2:15 — it is a real workflow
Switch to the n8n tab, canvas open.

> "Twenty-seven nodes. Trigger, fan out one item per record, triage, a switch
> with four named branches and a fallback."

Zoom to **Create payment link** and point at the two outputs.

> "Retry three times, and the second output is the error path — that's what you
> just saw fire. And there's a separate error workflow wired up for anything
> that escapes node-level handling."

Scroll to the **Route** node.

> "Five outputs, not four. The fifth is a fallback — if the classifier gets
> upgraded and starts returning a route this workflow doesn't handle, that
> record raises an alert instead of vanishing."

### 2:15–2:30 — email is real
Switch to Mailpit.

> "The emails are real emails, through real SMTP. Invoice with a payment link
> for the orders, an apology with a refund reference for the refund. Nothing
> was sent for the rejected spam and nothing was sent for the two waiting on a
> human."

### 2:30–2:45 — close
Back to the live view.

> "This whole thing runs on one machine with `make up` — no HubSpot sandbox, no
> Stripe account, no Slack app, no API keys. Every mock speaks the real
> vendor's API shape, so going live is a base URL and an auth header, not a
> rewrite.
>
> Repo's linked below."

---

## Optional extra beat (if you want a 3:15 version)

`make inject` drops a seventh record into the sheet mid-recording, then
`make run` again. It shows the workflow only picks up rows still marked `new` —
it does not reprocess the five it already handled. That idempotency question
comes up in every automation interview.

---

## Lines worth having ready

**"What if the LLM gets it wrong?"**
> Then policy catches it, because policy doesn't ask the LLM. Low confidence,
> large refund, large invoice — all three route to a human regardless of what
> the classifier said. And the Slack message always carries the reason, so a
> wrong decision is visible rather than buried.

**"Does this work with my actual HubSpot?"**
> The nodes are standard HTTP Request nodes pointed at HubSpot-shaped paths.
> Swap the base URL and attach a credential, or drop in n8n's native HubSpot
> node. The workflow's structure doesn't change.

**"How do you stop duplicates?"**
> Right now the sheet's status column is the lock — only `new` rows get picked
> up. With a real CRM I'd key on an external id so a replay can't create a
> second deal. I'd rather say that out loud than pretend the demo solves it.

**"How many records can it handle?"**
> This design calls triage once per record synchronously, which is fine into
> the low thousands a day. Past that, triage goes behind a queue and the
> workflow becomes a producer — n8n handles that with a sub-workflow per batch.

---

## Between takes

```bash
make reset
```

Puts the sheet, CRM, payments, Slack, email and run log back to the seed state
in under a second. n8n's own execution history is untouched, which is fine —
nobody films that.

## Thumbnail

The live view mid-run, with the Slack panel showing the red `#alerts` message
and a `needs_review` pill visible in the sheet. It communicates "this
automation knows when to stop" at a glance.
