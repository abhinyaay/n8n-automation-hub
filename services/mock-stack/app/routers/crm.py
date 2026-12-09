"""A stand-in for the HubSpot CRM v3 API.

Paths and the `{"properties": {...}}` envelope match HubSpot's, so the n8n
nodes that talk to this are the same nodes that would talk to HubSpot with a
different base URL and an auth header.
"""
from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..store import store

router = APIRouter(prefix="/crm/v3", tags=["crm (HubSpot mock)"])


class ObjectIn(BaseModel):
    properties: dict
    associations: dict | None = None


def _apply_latency() -> None:
    delay = int(store.chaos.get("crm_latency_ms") or 0)
    if delay > 0:
        time.sleep(delay / 1000)


@router.post("/objects/contacts")
def upsert_contact(payload: ObjectIn) -> dict:
    _apply_latency()
    if not payload.properties.get("email"):
        raise HTTPException(422, "email is required")
    contact, created = store.upsert_contact(payload.properties)
    contact["_created"] = created
    return contact


@router.get("/objects/contacts")
def list_contacts() -> dict:
    return {"results": list(store.contacts.values()), "total": len(store.contacts)}


@router.post("/objects/deals")
def create_deal(payload: ObjectIn) -> dict:
    _apply_latency()
    contact_id = (payload.associations or {}).get("contact")
    return store.create_deal(payload.properties, contact_id)


@router.patch("/objects/deals/{deal_id}")
def update_deal(deal_id: str, payload: ObjectIn) -> dict:
    deal = store.update_deal(deal_id, payload.properties)
    if deal is None:
        raise HTTPException(404, "deal not found")
    return deal


@router.get("/objects/deals")
def list_deals() -> dict:
    return {"results": list(store.deals.values()), "total": len(store.deals)}


@router.post("/objects/tasks")
def create_task(payload: ObjectIn) -> dict:
    """The human-review queue. Nothing downstream of this moves money."""
    _apply_latency()
    return store.create_task(payload.properties)


@router.get("/objects/tasks")
def list_tasks() -> dict:
    return {"results": list(store.tasks.values()), "total": len(store.tasks)}
