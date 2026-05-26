"""Integration tests for the FastAPI webhook ingestion endpoints."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from revops_hub.api.app import create_app
from revops_hub.db.session import SessionLocal
from revops_hub.models.event import Event
from revops_hub.models.tenant import Tenant

pytestmark = pytest.mark.integration


@pytest.fixture
def client(pg_engine, monkeypatch):
    """Build a TestClient pointed at the integration Postgres engine."""

    # Re-bind the project-wide SessionLocal to the integration engine.
    SessionLocal.configure(bind=pg_engine)
    # Disable signature verification by leaving the placeholder secret in place.
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "__PLACEHOLDER__")
    monkeypatch.setenv("CONNECTOR_MODE", "mock")

    with Session(pg_engine, future=True) as session:
        session.add(Tenant(slug="acme", name="Acme"))
        session.commit()

    app = create_app()
    return TestClient(app)


def _stripe_sig(raw: bytes, secret: str, ts: int | None = None) -> str:
    ts = ts or int(time.time())
    sig = hmac.new(secret.encode("utf-8"), f"{ts}.".encode("utf-8") + raw, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


def test_stripe_webhook_persists_event_and_is_idempotent(client) -> None:
    payload = {"id": "evt_int_001", "type": "checkout.session.completed", "data": {"object": {}}}
    raw = json.dumps(payload).encode("utf-8")
    headers = {"Stripe-Signature": "t=0,v1=placeholder-sig-ignored"}

    r1 = client.post("/v1/webhooks/acme/stripe", data=raw, headers=headers)
    r2 = client.post("/v1/webhooks/acme/stripe", data=raw, headers=headers)

    assert r1.status_code == 200
    assert r1.json()["duplicate"] is False
    assert r2.status_code == 200
    assert r2.json()["duplicate"] is True
    assert r1.json()["event_id"] == r2.json()["event_id"]


def test_generic_webhook_uses_headers_for_idempotency(client) -> None:
    payload = {"first_name": "Jake", "last_name": "Peralta", "email": "j@bigco.test"}
    r = client.post(
        "/v1/webhooks/acme/forms",
        json=payload,
        headers={"X-Event-Type": "lead.high_value", "X-Idempotency-Key": "lead_int_001"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["duplicate"] is False
    assert body["event_id"]


def test_stripe_webhook_rejects_bad_signature_when_secret_configured(client, monkeypatch) -> None:
    real_secret = "whsec_int_test_secret"  # noqa: S105
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", real_secret)
    # Force settings to re-read the env var
    from revops_hub.config.settings import get_settings

    get_settings.cache_clear()

    payload = {"id": "evt_int_bad_sig", "type": "x"}
    raw = json.dumps(payload).encode("utf-8")
    bad_header = "t=0,v1=000000000000000000000000000000000000000000000000000000000000dead"

    r = client.post("/v1/webhooks/acme/stripe", data=raw, headers={"Stripe-Signature": bad_header})
    assert r.status_code == 400
