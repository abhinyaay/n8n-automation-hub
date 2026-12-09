"""Routing is the business logic. If it drifts, money moves without a human."""
import pytest

from app.store import SEED_ROWS
from app.triage import _rules, enforce_policy, triage

BY_ID = {row["record_id"]: row for row in SEED_ROWS}


@pytest.mark.parametrize(
    "record_id,expected_route",
    [
        ("ORD-4412", "invoice"),       # clean 2,480 order
        ("ORD-4413", "refund"),        # 410 refund, under the ceiling
        ("ORD-4414", "human_review"),  # 61,500 — over the invoice ceiling
        ("ORD-4415", "reject"),        # spam
        ("ORD-4416", "invoice"),       # 890 renewal
        ("ORD-4417", "human_review"),  # 15,750 refund — way over the ceiling
    ],
)
def test_seed_rows_route_as_documented(record_id, expected_route):
    assert triage(BY_ID[record_id]).route == expected_route


def test_large_refund_is_taken_away_from_the_classifier():
    record = dict(BY_ID["ORD-4413"], amount=25_000.0)
    decision = triage(record)
    assert decision.route == "human_review"
    assert decision.requires_human is True
    assert any("ceiling" in note for note in decision.policy_notes)


def test_small_refund_stays_automatic():
    decision = triage(dict(BY_ID["ORD-4413"], amount=120.0))
    assert decision.route == "refund"
    assert decision.requires_human is False
    assert decision.policy_notes == []


def test_repeat_complaint_is_p1():
    assert _rules(BY_ID["ORD-4417"]).priority == "p1"


def test_deadline_language_raises_priority_on_an_order():
    assert _rules(BY_ID["ORD-4414"]).priority == "p1"


def test_low_confidence_is_sent_to_a_human_even_when_the_route_looks_fine():
    decision = _rules(BY_ID["ORD-4412"])
    decision.confidence = 0.3
    decision = enforce_policy(decision, BY_ID["ORD-4412"])
    assert decision.route == "human_review"
    assert any("confidence" in note for note in decision.policy_notes)


def test_rejection_is_not_second_guessed_by_the_confidence_floor():
    record = BY_ID["ORD-4415"]
    decision = _rules(record)
    decision.confidence = 0.1
    assert enforce_policy(decision, record).route == "reject"


def test_every_decision_carries_a_reason():
    for record in SEED_ROWS:
        decision = triage(record)
        assert decision.reason.strip()
        assert decision.summary.strip()
        assert decision.route in {"invoice", "refund", "human_review", "reject"}
