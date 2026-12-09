"""A stand-in for a Stripe-shaped payment processor.

This is the one service that can be made to fail on purpose
(`POST /admin/chaos`), because retry behaviour and failure alerting are the
part of an automation that actually gets tested in production whether you
planned to or not.
"""
from __future__ import annotations

import random

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..store import store

router = APIRouter(prefix="/payments/v1", tags=["payments (Stripe-shaped mock)"])


class PaymentLinkIn(BaseModel):
    amount: float = Field(gt=0)
    currency: str = "usd"
    customer_email: str
    description: str | None = None
    metadata: dict = Field(default_factory=dict)


class RefundIn(BaseModel):
    amount: float = Field(gt=0)
    currency: str = "usd"
    reason: str | None = None
    charge: str | None = None
    metadata: dict = Field(default_factory=dict)


def _maybe_fail(operation: str, record_id: str | None = None) -> None:
    """Fail if the chaos knobs say to. 503 is deliberate: it is the status an
    n8n HTTP Request node is configured to retry on.

    Every rejection is tallied against the record, because the workflow
    cannot count its own retries — an n8n node does not know how many times
    it was re-run — and this is the service that turned the call away.
    """
    remaining = int(store.chaos.get("payments_fail_next") or 0)
    if remaining > 0:
        store.chaos["payments_fail_next"] = remaining - 1
        store.note_rejected_call(record_id)
        raise HTTPException(
            503,
            f"payment provider unavailable (injected failure, {remaining - 1} more queued)",
        )

    rate = float(store.chaos.get("payments_fail_rate") or 0.0)
    if rate > 0 and random.random() < rate:
        store.note_rejected_call(record_id)
        raise HTTPException(503, f"payment provider unavailable (injected, {operation})")


@router.post("/payment_links")
def create_payment_link(payload: PaymentLinkIn) -> dict:
    _maybe_fail("payment_links", payload.metadata.get("record_id"))
    return store.create_payment_link(payload.model_dump())


@router.post("/refunds")
def create_refund(payload: RefundIn) -> dict:
    _maybe_fail("refunds", payload.metadata.get("record_id"))
    return store.create_refund(payload.model_dump())


@router.get("/payment_links")
def list_payment_links() -> dict:
    return {"data": list(store.payment_links.values())}


@router.get("/refunds")
def list_refunds() -> dict:
    return {"data": list(store.refunds.values())}
