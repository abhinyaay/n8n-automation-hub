"""The mock stack has to behave like the vendors it stands in for."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.store import store


@pytest.fixture(autouse=True)
def fresh():
    store.reset()
    yield
    store.reset()


@pytest.fixture
def client():
    return TestClient(app)


def test_sheet_starts_with_six_unprocessed_rows(client):
    rows = client.get("/sheets/rows", params={"status": "new"}).json()
    assert len(rows) == 6


def test_row_status_writes_back(client):
    response = client.patch("/sheets/rows/2", json={"status": "invoiced", "note": "plink_00001"})
    assert response.status_code == 200
    assert response.json()["status"] == "invoiced"
    assert client.get("/sheets/rows", params={"status": "new"}).json().__len__() == 5


def test_contact_upsert_is_idempotent_on_email(client):
    first = client.post(
        "/crm/v3/objects/contacts", json={"properties": {"email": "a@b.test", "firstname": "A"}}
    ).json()
    second = client.post(
        "/crm/v3/objects/contacts", json={"properties": {"email": "A@B.test", "lastname": "B"}}
    ).json()
    assert first["id"] == second["id"]
    assert second["_created"] is False
    assert client.get("/crm/v3/objects/contacts").json()["total"] == 1


def test_injected_payment_failure_returns_503_then_recovers(client):
    client.post("/admin/chaos", json={"payments_fail_next": 2})
    payload = {"amount": 100, "customer_email": "a@b.test"}
    assert client.post("/payments/v1/payment_links", json=payload).status_code == 503
    assert client.post("/payments/v1/payment_links", json=payload).status_code == 503
    assert client.post("/payments/v1/payment_links", json=payload).status_code == 200


def test_triage_endpoint_returns_a_decision_with_policy_notes(client):
    record = client.get("/sheets/rows").json()[5]  # ORD-4417, the 15,750 refund
    body = client.post("/triage", json=record).json()
    assert body["decision"]["route"] == "human_review"
    assert body["decision"]["requires_human"] is True
    assert body["decision"]["policy_notes"]


def test_run_log_counts_retries(client):
    client.post("/runs", json={"record_id": "ORD-1", "outcome": "completed", "attempts": 3,
                               "route": "invoice", "duration_ms": 120})
    client.post("/runs", json={"record_id": "ORD-2", "outcome": "failed", "attempts": 4,
                               "route": "refund", "duration_ms": 300})
    stats = client.get("/runs/stats").json()
    assert stats["total"] == 2
    assert stats["retries"] == 5
    assert stats["by_outcome"]["failed"] == 1


def test_slack_messages_are_readable_per_channel(client):
    client.post("/slack/webhook/alerts", json={"text": "boom", "level": "alert"})
    client.post("/slack/webhook/ops", json={"text": "fine"})
    assert len(client.get("/slack/messages", params={"channel": "alerts"}).json()) == 1


def test_reset_restores_the_seed(client):
    client.patch("/sheets/rows/2", json={"status": "invoiced"})
    client.post("/admin/reset")
    assert len(client.get("/sheets/rows", params={"status": "new"}).json()) == 6
