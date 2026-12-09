"""Email relay.

n8n posts JSON here and this hands it to Mailpit over SMTP, so the workflow
needs no SMTP credential stored in n8n and the message still lands in a real
mail client at http://localhost:8025.
"""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..config import get_settings
from ..store import store

log = logging.getLogger(__name__)
router = APIRouter(prefix="/email", tags=["email (SMTP relay to Mailpit)"])


class EmailIn(BaseModel):
    to: str
    subject: str
    body: str
    sender: str = Field(default="ops@grayline.test", alias="from")

    model_config = {"populate_by_name": True}


@router.post("/send")
def send(payload: EmailIn) -> dict:
    settings = get_settings()
    message = EmailMessage()
    message["From"] = payload.sender
    message["To"] = payload.to
    message["Subject"] = payload.subject
    message.set_content(payload.body)

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            smtp.send_message(message)
        record = store.record_email(payload.model_dump(), True, "relayed to Mailpit")
        return {"ok": True, "id": record["id"], "inbox": "http://localhost:8025"}
    except Exception as exc:
        # Recorded either way: an automation that silently drops mail is worse
        # than one that fails loudly.
        log.warning("SMTP relay failed: %s", exc)
        record = store.record_email(payload.model_dump(), False, str(exc))
        return {"ok": False, "id": record["id"], "error": str(exc)}


@router.get("/sent")
def list_sent(limit: int = 50) -> list[dict]:
    return store.emails[:limit]
