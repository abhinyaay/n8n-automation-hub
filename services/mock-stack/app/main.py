"""The mock SaaS stack the n8n workflow talks to.

Five "vendors" and an ops layer in one container:

  /sheets/*      Google Sheets-shaped record source
  /crm/v3/*      HubSpot-shaped CRM
  /payments/v1/* Stripe-shaped payment processor (can be made to fail)
  /slack/*       Slack incoming webhook + readable feed
  /email/*       JSON -> SMTP relay into Mailpit
  /triage        the LLM (or rule) decision for one record
  /runs          the audit log the workflow writes to
  /admin/*       chaos injection and reset, for demos

Every path is shaped like the real vendor's, so moving to production is a
change of base URL and an auth header, not a rewrite of the workflow.
"""
from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .routers import crm, email, ops, payments, sheets, slack

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

STATIC = Path(__file__).parent / "static"

app = FastAPI(
    title="Automation Hub — mock SaaS stack",
    version="1.0.0",
    description=__doc__,
)
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)

for router in (sheets.router, crm.router, payments.router, slack.router, email.router, ops.router):
    app.include_router(router)


@app.get("/health")
def health() -> dict:
    settings = get_settings()
    return {
        "status": "ok",
        "triage_engine": "claude" if settings.llm_enabled else "rules (no API key set)",
        "smtp": f"{settings.smtp_host}:{settings.smtp_port}",
    }


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(STATIC / "index.html")
