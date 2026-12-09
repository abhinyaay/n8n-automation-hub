"""A stand-in for a Slack incoming webhook, plus a feed to read it back.

Real Slack webhooks answer `ok` and show you nothing, which makes a demo hard
to film. This keeps the messages so the dashboard can render the channel.
"""
from __future__ import annotations

from fastapi import APIRouter

from ..store import store

router = APIRouter(prefix="/slack", tags=["slack (incoming webhook mock)"])


@router.post("/webhook/{channel}")
def post_message(channel: str, payload: dict) -> dict:
    message = store.post_slack(channel, payload)
    return {"ok": True, "channel": channel, "ts": message["ts"]}


@router.get("/messages")
def list_messages(channel: str | None = None, limit: int = 50) -> list[dict]:
    messages = store.slack
    if channel:
        messages = [message for message in messages if message["channel"] == channel]
    return messages[:limit]
