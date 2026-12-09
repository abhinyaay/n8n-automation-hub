"""A stand-in for the Google Sheets API.

Two surfaces on purpose: the Google-shaped `values` endpoints, so you can see
the real call shape, and a flatter `/sheets/rows` that the workflow actually
uses. Real builds end up with exactly this split -- a thin adapter over the
vendor API so the workflow logic does not care about A1 notation.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..store import store

router = APIRouter(prefix="/sheets", tags=["sheets (Google Sheets mock)"])

COLUMNS = [
    "record_id", "company", "contact_name", "email", "country",
    "amount", "currency", "type", "message", "status", "note",
]


class RowStatus(BaseModel):
    status: str
    note: str = ""


@router.get("/rows")
def list_rows(status: str | None = None) -> list[dict]:
    """What the n8n workflow calls: give me the rows that still need work."""
    return store.rows(status)


@router.patch("/rows/{row_number}")
def set_row_status(row_number: int, payload: RowStatus) -> dict:
    row = store.update_row(row_number, status=payload.status, note=payload.note)
    if row is None:
        raise HTTPException(404, f"row {row_number} not found")
    return row


@router.post("/rows")
def append_row(payload: dict) -> dict:
    """Used by `make inject` to drop a new record in mid-demo."""
    required = {"record_id", "company", "email", "amount", "type", "message"}
    missing = required - payload.keys()
    if missing:
        raise HTTPException(422, f"missing fields: {sorted(missing)}")
    return store.add_row(payload)


@router.get("/v4/spreadsheets/{spreadsheet_id}/values/{cell_range}")
def get_values(spreadsheet_id: str, cell_range: str) -> dict:
    """Google-shaped read, header row included."""
    rows = store.rows()
    return {
        "range": cell_range,
        "majorDimension": "ROWS",
        "values": [COLUMNS] + [[str(row.get(column, "")) for column in COLUMNS] for row in rows],
    }
