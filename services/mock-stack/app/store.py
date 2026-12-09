"""In-memory store for the mock SaaS stack.

Deliberately not a database. This exists so a workflow can be demonstrated
end to end without anyone creating a HubSpot sandbox, a Stripe test account,
a Slack app and a Google service account first. `make reset` wipes it.
"""
from __future__ import annotations

import itertools
import threading
from datetime import datetime, timezone
from typing import Any

_lock = threading.RLock()
_counters: dict[str, itertools.count] = {}


def _next(prefix: str) -> str:
    with _lock:
        if prefix not in _counters:
            _counters[prefix] = itertools.count(1)
        return f"{prefix}_{next(_counters[prefix]):05d}"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    """Everything the mock stack remembers."""

    def __init__(self) -> None:
        self.contacts: dict[str, dict] = {}
        self.deals: dict[str, dict] = {}
        self.tasks: dict[str, dict] = {}
        self.sheet_rows: list[dict] = []
        self.payment_links: dict[str, dict] = {}
        self.refunds: dict[str, dict] = {}
        self.slack: list[dict] = []
        self.emails: list[dict] = []
        self.runs: list[dict] = []
        self.triage_calls: list[dict] = []
        #: How many upstream calls this service rejected, per record. The
        #: workflow reports attempts=1 for every run because an n8n node has
        #: no view of how many times it was retried — so the counter read
        #: "0 retries" on screen while the sheet row next to it said "after
        #: 3 attempts". The service doing the rejecting is the one that can
        #: count honestly, so it does.
        self.rejected_calls: dict[str, int] = {}

        # Chaos knobs, used to demonstrate retries and the failure alert path.
        self.chaos: dict[str, Any] = {
            "payments_fail_rate": 0.0,
            "payments_fail_next": 0,
            "crm_latency_ms": 0,
        }
        self.reset()

    # ---------------------------------------------------------------- lifecycle
    def reset(self) -> None:
        with _lock:
            self.contacts.clear()
            self.deals.clear()
            self.tasks.clear()
            self.payment_links.clear()
            self.refunds.clear()
            self.slack.clear()
            self.emails.clear()
            self.runs.clear()
            self.triage_calls.clear()
            self.rejected_calls.clear()
            self.chaos.update(
                {"payments_fail_rate": 0.0, "payments_fail_next": 0, "crm_latency_ms": 0}
            )
            _counters.clear()
            self.sheet_rows = [dict(row) for row in SEED_ROWS]

    # ------------------------------------------------------------------- sheets
    def rows(self, status: str | None = None) -> list[dict]:
        with _lock:
            if status is None:
                return [dict(row) for row in self.sheet_rows]
            return [dict(row) for row in self.sheet_rows if row["status"] == status]

    def update_row(self, row_number: int, **fields: Any) -> dict | None:
        with _lock:
            for row in self.sheet_rows:
                if row["row"] == row_number:
                    row.update(fields)
                    row["updated_at"] = now()
                    return dict(row)
        return None

    def add_row(self, payload: dict) -> dict:
        with _lock:
            row = {
                "row": (max((r["row"] for r in self.sheet_rows), default=1) + 1),
                "status": "new",
                "created_at": now(),
                "updated_at": None,
                "note": "",
                **payload,
            }
            self.sheet_rows.append(row)
            return dict(row)

    # ---------------------------------------------------------------------- crm
    def upsert_contact(self, properties: dict) -> tuple[dict, bool]:
        email = (properties.get("email") or "").strip().lower()
        with _lock:
            for contact in self.contacts.values():
                if contact["properties"].get("email", "").lower() == email:
                    contact["properties"].update(properties)
                    contact["updatedAt"] = now()
                    return dict(contact), False
            contact = {
                "id": _next("contact"),
                "properties": dict(properties),
                "createdAt": now(),
                "updatedAt": now(),
            }
            self.contacts[contact["id"]] = contact
            return dict(contact), True

    def create_deal(self, properties: dict, contact_id: str | None) -> dict:
        with _lock:
            deal = {
                "id": _next("deal"),
                "properties": dict(properties),
                "associations": {"contact": contact_id},
                "createdAt": now(),
                "updatedAt": now(),
            }
            self.deals[deal["id"]] = deal
            return dict(deal)

    def update_deal(self, deal_id: str, properties: dict) -> dict | None:
        with _lock:
            deal = self.deals.get(deal_id)
            if deal is None:
                return None
            deal["properties"].update(properties)
            deal["updatedAt"] = now()
            return dict(deal)

    def create_task(self, properties: dict) -> dict:
        with _lock:
            task = {
                "id": _next("task"),
                "properties": dict(properties),
                "status": "open",
                "createdAt": now(),
            }
            self.tasks[task["id"]] = task
            return dict(task)

    # ----------------------------------------------------------------- payments
    def create_payment_link(self, payload: dict) -> dict:
        with _lock:
            link = {
                "id": _next("plink"),
                "object": "payment_link",
                "amount": payload["amount"],
                "currency": payload.get("currency", "usd"),
                "customer_email": payload.get("customer_email"),
                "description": payload.get("description"),
                "metadata": payload.get("metadata", {}),
                "created": now(),
            }
            link["url"] = f"https://pay.example.test/l/{link['id']}"
            self.payment_links[link["id"]] = link
            return dict(link)

    def create_refund(self, payload: dict) -> dict:
        with _lock:
            refund = {
                "id": _next("refund"),
                "object": "refund",
                "amount": payload["amount"],
                "currency": payload.get("currency", "usd"),
                "reason": payload.get("reason"),
                "charge": payload.get("charge"),
                "status": "succeeded",
                "created": now(),
            }
            self.refunds[refund["id"]] = refund
            return dict(refund)

    # -------------------------------------------------------------- slack/email
    def post_slack(self, channel: str, payload: dict) -> dict:
        with _lock:
            message = {
                "ts": now(),
                "channel": channel,
                "text": payload.get("text", ""),
                "blocks": payload.get("blocks", []),
                "level": payload.get("level", "info"),
            }
            self.slack.insert(0, message)
            return dict(message)

    def record_email(self, payload: dict, delivered: bool, detail: str) -> dict:
        with _lock:
            email = {
                "id": _next("email"),
                "to": payload["to"],
                "subject": payload["subject"],
                "body": payload["body"],
                "delivered": delivered,
                "detail": detail,
                "sent_at": now(),
            }
            self.emails.insert(0, email)
            return dict(email)

    # ---------------------------------------------------------------- run audit
    def note_rejected_call(self, record_id: str | None) -> None:
        if not record_id:
            return
        with _lock:
            self.rejected_calls[record_id] = self.rejected_calls.get(record_id, 0) + 1

    def record_run(self, payload: dict) -> dict:
        with _lock:
            entry = {
                "id": _next("run"),
                "logged_at": now(),
                **payload,
            }
            # The workflow cannot see its own retries, so correct its count
            # from what this service actually turned away.
            rejected = self.rejected_calls.get(entry.get("record_id"), 0)
            if rejected:
                entry["attempts"] = max(int(entry.get("attempts") or 1), rejected + 1)
            self.runs.insert(0, entry)
            return dict(entry)

    def run_stats(self) -> dict:
        with _lock:
            total = len(self.runs)
            by_outcome: dict[str, int] = {}
            by_route: dict[str, int] = {}
            for run in self.runs:
                by_outcome[run.get("outcome", "unknown")] = (
                    by_outcome.get(run.get("outcome", "unknown"), 0) + 1
                )
                route = run.get("route")
                if route:
                    by_route[route] = by_route.get(route, 0) + 1
            durations = [r["duration_ms"] for r in self.runs if r.get("duration_ms")]
            return {
                "total": total,
                "by_outcome": by_outcome,
                "by_route": by_route,
                "avg_duration_ms": round(sum(durations) / len(durations)) if durations else 0,
                "retries": sum(r.get("attempts", 1) - 1 for r in self.runs),
            }


# The seed sheet. Each row is a different branch of the workflow on purpose,
# so one run exercises every path -- including the two that must never move
# money without a human.
SEED_ROWS: list[dict] = [
    {
        "row": 2,
        "record_id": "ORD-4412",
        "company": "Baxter & Vale Interiors",
        "contact_name": "Dana Whitlock",
        "email": "dana@baxtervale.test",
        "country": "US",
        "amount": 2480.00,
        "currency": "usd",
        "type": "new_order",
        "message": "Approved the quote on the call today. Please invoice us, PO number is BV-9981. Net 30 as usual.",
        "status": "new",
        "note": "",
        "created_at": "2026-02-02T09:14:00+00:00",
        "updated_at": None,
    },
    {
        "row": 3,
        "record_id": "ORD-4413",
        "company": "Hollinger Freight",
        "contact_name": "Marcus Reeve",
        "email": "m.reeve@hollingerfreight.test",
        "country": "US",
        "amount": 410.00,
        "currency": "usd",
        "type": "complaint",
        "message": "Shipment 88120 arrived two days late and one pallet was damaged. We want the freight charge refunded, not a credit note.",
        "status": "new",
        "note": "",
        "created_at": "2026-02-02T09:31:00+00:00",
        "updated_at": None,
    },
    {
        "row": 4,
        "record_id": "ORD-4414",
        "company": "Northwind Logistics",
        "contact_name": "Priya Raman",
        "email": "priya.raman@northwind.test",
        "country": "GB",
        "amount": 61500.00,
        "currency": "usd",
        "type": "new_order",
        "message": "Board signed off the platform migration. Full amount up front against SOW-04. Need this before end of quarter.",
        "status": "new",
        "note": "",
        "created_at": "2026-02-02T10:02:00+00:00",
        "updated_at": None,
    },
    {
        "row": 5,
        "record_id": "ORD-4415",
        "company": "unknown",
        "contact_name": "",
        "email": "winner@crypto-giveaway.test",
        "country": "",
        "amount": 0.00,
        "currency": "usd",
        "type": "inbound",
        "message": "CONGRATULATIONS you have been selected click here to claim your reward now!!!",
        "status": "new",
        "note": "",
        "created_at": "2026-02-02T10:07:00+00:00",
        "updated_at": None,
    },
    {
        "row": 6,
        "record_id": "ORD-4416",
        "company": "Cedarline Dental Group",
        "contact_name": "Ruth Okafor",
        "email": "ruth@cedarlinedental.test",
        "country": "US",
        "amount": 890.00,
        "currency": "usd",
        "type": "renewal",
        "message": "Happy to renew the maintenance plan for another year. Same card as last time is fine.",
        "status": "new",
        "note": "",
        "created_at": "2026-02-02T10:24:00+00:00",
        "updated_at": None,
    },
    {
        "row": 7,
        "record_id": "ORD-4417",
        "company": "Teller & Brandt LLP",
        "contact_name": "Sam Teller",
        "email": "steller@tellerbrandt.test",
        "country": "US",
        "amount": 15750.00,
        "currency": "usd",
        "type": "complaint",
        "message": "We were double charged in January. Two identical invoices, both paid. Please refund one immediately, this is the third time I have asked.",
        "status": "new",
        "note": "",
        "created_at": "2026-02-02T10:41:00+00:00",
        "updated_at": None,
    },
]

store = Store()
