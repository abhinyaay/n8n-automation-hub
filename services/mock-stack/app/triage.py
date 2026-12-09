"""Decide what each inbound record needs.

Two engines behind one JSON shape:

  rules   deterministic, free, instant, and the default. Good demos are
          repeatable demos.
  claude  classifies with the same output contract when a key is present.

Either way the decision is then passed through `enforce_policy`, which
overrides the classifier on anything involving money above a threshold. The
model proposes; policy decides. That boundary is the whole reason a business
will let a workflow like this near their payment processor.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import asdict, dataclass, field

from .config import get_settings

log = logging.getLogger(__name__)

ROUTES = ("invoice", "refund", "human_review", "reject")

SYSTEM_PROMPT = """You triage inbound business records for an operations team.

Return ONLY a JSON object, no prose, with exactly these keys:
  route            one of "invoice", "refund", "human_review", "reject"
  priority         one of "p1", "p2", "p3"
  owner            one of "finance", "support", "sales", "none"
  reason           one short sentence, under 160 characters
  confidence       a number from 0 to 1
  summary          one neutral sentence describing what the customer wants

Guidance:
- "invoice"      a genuine order or renewal that should be billed
- "refund"       a clear, small, well-evidenced refund request
- "human_review" anything large, ambiguous, angry, repeated, or legally risky
- "reject"       spam, phishing, or an obviously fake record
- p1 is for an escalation, a repeat complaint, or a deadline at risk."""

SPAM_PATTERNS = (
    r"\bcongratulations\b",
    r"\bclaim your\b",
    r"\bgiveaway\b",
    r"\bclick here\b",
    r"\bcrypto\b",
    r"\bwinner\b",
    r"!!!",
)

REFUND_PATTERNS = (r"\brefund", r"\bcharge.?back", r"\bmoney back\b", r"\bdouble.?charg")
ESCALATION_PATTERNS = (
    r"\bthird time\b",
    r"\bsecond time\b",
    r"\bimmediately\b",
    r"\bunacceptable\b",
    r"\bescalat",
    r"\blegal\b",
    r"\bcancel our (?:contract|account)\b",
)
URGENCY_PATTERNS = (r"\bend of quarter\b", r"\basap\b", r"\burgent\b", r"\bbefore end of\b")


@dataclass
class Decision:
    route: str
    priority: str
    owner: str
    reason: str
    summary: str
    confidence: float
    engine: str
    requires_human: bool = False
    policy_notes: list[str] = field(default_factory=list)

    def dict(self) -> dict:
        return asdict(self)


def _matches(text: str, patterns: tuple[str, ...]) -> bool:
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)


def _rules(record: dict) -> Decision:
    message = str(record.get("message", ""))
    company = str(record.get("company", "")).strip().lower()
    email = str(record.get("email", "")).lower()
    amount = float(record.get("amount") or 0)
    kind = str(record.get("type", "")).lower()

    looks_fake = company in {"", "unknown", "n/a"} or not record.get("contact_name")

    if _matches(message, SPAM_PATTERNS) or (looks_fake and amount <= 0):
        return Decision(
            route="reject",
            priority="p3",
            owner="none",
            reason="Spam signals in the message and no verifiable company.",
            summary="Unsolicited message with no legitimate request.",
            confidence=0.95,
            engine="rules",
        )

    escalated = _matches(message, ESCALATION_PATTERNS)
    wants_refund = _matches(message, REFUND_PATTERNS)

    if wants_refund or kind == "complaint":
        return Decision(
            route="refund",
            priority="p1" if escalated else "p2",
            owner="finance" if not escalated else "support",
            reason=f"Customer is asking for money back ({amount:.2f} {record.get('currency', 'usd')}).",
            summary="Refund requested following a service failure or billing error.",
            confidence=0.78 if escalated else 0.86,
            engine="rules",
        )

    if kind in {"new_order", "renewal"} and amount > 0:
        return Decision(
            route="invoice",
            priority="p1" if _matches(message, URGENCY_PATTERNS) else "p2",
            owner="sales",
            reason=f"Confirmed {kind.replace('_', ' ')} for {amount:.2f} {record.get('currency', 'usd')}.",
            summary="Customer has approved the work and expects to be billed.",
            confidence=0.9,
            engine="rules",
        )

    return Decision(
        route="human_review",
        priority="p2",
        owner="support",
        reason="Intent is not clear enough to act on automatically.",
        summary="Inbound message that does not match a known pattern.",
        confidence=0.4,
        engine="rules",
    )


def _claude(record: dict) -> Decision | None:
    settings = get_settings()
    try:
        from anthropic import Anthropic

        client = Anthropic(api_key=settings.anthropic_api_key)
        payload = {
            key: record.get(key)
            for key in ("record_id", "company", "contact_name", "email", "country",
                        "amount", "currency", "type", "message")
        }
        response = client.messages.create(
            model=settings.anthropic_model,
            max_tokens=400,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": json.dumps(payload, indent=2)}],
        )
        text = "".join(
            block.text for block in response.content if getattr(block, "type", "") == "text"
        )
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            return None
        parsed = json.loads(match.group(0))

        route = str(parsed.get("route", "")).lower()
        if route not in ROUTES:
            log.warning("model returned unknown route %r, falling back to review", route)
            route = "human_review"

        return Decision(
            route=route,
            priority=str(parsed.get("priority", "p2")).lower(),
            owner=str(parsed.get("owner", "support")).lower(),
            reason=str(parsed.get("reason", ""))[:200],
            summary=str(parsed.get("summary", ""))[:300],
            confidence=max(0.0, min(1.0, float(parsed.get("confidence", 0.5)))),
            engine="claude",
        )
    except Exception as exc:
        log.warning("triage via Claude failed, using rules: %s", exc)
        return None


def enforce_policy(decision: Decision, record: dict) -> Decision:
    """Hard limits that the classifier is not allowed to talk its way past."""
    settings = get_settings()
    amount = float(record.get("amount") or 0)
    notes: list[str] = []

    if decision.route == "refund" and amount > settings.auto_refund_ceiling:
        notes.append(
            f"refund of {amount:.2f} exceeds the {settings.auto_refund_ceiling:.0f} "
            "auto-approval ceiling"
        )
        decision.route = "human_review"
        decision.owner = "finance"

    if decision.route == "invoice" and amount > settings.auto_invoice_ceiling:
        notes.append(
            f"invoice of {amount:.2f} exceeds the {settings.auto_invoice_ceiling:.0f} "
            "auto-approval ceiling"
        )
        decision.route = "human_review"
        decision.owner = "sales"

    if decision.confidence < 0.6 and decision.route != "reject":
        notes.append(f"confidence {decision.confidence:.2f} below the 0.60 floor")
        decision.route = "human_review"

    decision.requires_human = decision.route == "human_review"
    decision.policy_notes = notes
    return decision


def triage(record: dict) -> Decision:
    settings = get_settings()
    decision = _claude(record) if settings.llm_enabled else None
    if decision is None:
        decision = _rules(record)
    return enforce_policy(decision, record)
