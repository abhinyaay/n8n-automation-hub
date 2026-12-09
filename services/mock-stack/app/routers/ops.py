"""Triage, the run log, and the chaos controls."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..config import get_settings
from ..store import now, store
from ..triage import triage

router = APIRouter(tags=["ops"])


class ChaosIn(BaseModel):
    payments_fail_rate: float | None = Field(default=None, ge=0, le=1)
    payments_fail_next: int | None = Field(default=None, ge=0, le=20)
    crm_latency_ms: int | None = Field(default=None, ge=0, le=10000)


class RunIn(BaseModel):
    execution_id: str | None = None
    record_id: str
    route: str | None = None
    outcome: str  # completed | failed | skipped
    attempts: int = 1
    duration_ms: int | None = None
    priority: str | None = None
    engine: str | None = None
    detail: str | None = None
    artifacts: dict = Field(default_factory=dict)


@router.post("/triage")
def triage_record(record: dict) -> dict:
    """One record in, one decision out. Called once per row by the workflow."""
    decision = triage(record).dict()
    store.triage_calls.insert(
        0, {"record_id": record.get("record_id"), "decision": decision, "at": now()}
    )
    return {"record_id": record.get("record_id"), "decision": decision}


@router.post("/runs")
def log_run(payload: RunIn) -> dict:
    return store.record_run(payload.model_dump())


@router.get("/runs")
def list_runs(limit: int = 100) -> list[dict]:
    return store.runs[:limit]


@router.get("/runs/stats")
def run_stats() -> dict:
    return store.run_stats()


@router.post("/admin/chaos")
def set_chaos(payload: ChaosIn) -> dict:
    """Make the payment provider fail on demand, to demonstrate retries and
    the failure-alert workflow without waiting for a real outage."""
    for key, value in payload.model_dump(exclude_none=True).items():
        store.chaos[key] = value
    return dict(store.chaos)


@router.get("/admin/chaos")
def get_chaos() -> dict:
    return dict(store.chaos)


@router.post("/admin/reset")
def reset() -> dict:
    """Put the sheet, CRM, payments, Slack and run log back to the seed state.
    Run this between takes."""
    store.reset()
    return {"ok": True, "rows": len(store.sheet_rows)}


@router.get("/state")
def state() -> dict:
    """Everything at once, for the dashboard."""
    settings = get_settings()
    return {
        "triage_engine": "claude" if settings.llm_enabled else "rules",
        "thresholds": {
            "auto_refund_ceiling": settings.auto_refund_ceiling,
            "auto_invoice_ceiling": settings.auto_invoice_ceiling,
        },
        "rows": store.rows(),
        "contacts": list(store.contacts.values()),
        "deals": list(store.deals.values()),
        "tasks": list(store.tasks.values()),
        "payment_links": list(store.payment_links.values()),
        "refunds": list(store.refunds.values()),
        "slack": store.slack[:40],
        "emails": store.emails[:20],
        "runs": store.runs[:40],
        "stats": store.run_stats(),
        "chaos": dict(store.chaos),
    }
