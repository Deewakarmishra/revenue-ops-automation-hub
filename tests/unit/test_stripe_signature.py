"""Tests for the Stripe-compatible HMAC signature verifier."""

from __future__ import annotations

import hashlib
import hmac

import pytest

from revops_hub.connectors.stripe_signature import StripeSignatureError, verify_signature

SECRET = "whsec_test_supersecret"  # noqa: S105 — test fixture


def _sign(raw: bytes, secret: str, timestamp: int) -> str:
    msg = f"{timestamp}.".encode("utf-8") + raw
    sig = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={sig}"


@pytest.mark.unit
def test_verify_signature_valid() -> None:
    raw = b'{"id":"evt_123"}'
    ts = 1_700_000_000
    header = _sign(raw, SECRET, ts)
    parsed_ts = verify_signature(raw_body=raw, header=header, secret=SECRET, tolerance_seconds=0)
    assert parsed_ts == ts


@pytest.mark.unit
def test_verify_signature_rejects_tampered_body() -> None:
    ts = 1_700_000_000
    header = _sign(b'{"id":"evt_123"}', SECRET, ts)
    with pytest.raises(StripeSignatureError):
        verify_signature(
            raw_body=b'{"id":"evt_DIFFERENT"}', header=header, secret=SECRET, tolerance_seconds=0
        )


@pytest.mark.unit
def test_verify_signature_rejects_outside_tolerance() -> None:
    raw = b"{}"
    ts = 1_700_000_000
    header = _sign(raw, SECRET, ts)
    with pytest.raises(StripeSignatureError):
        verify_signature(
            raw_body=raw,
            header=header,
            secret=SECRET,
            tolerance_seconds=300,
            now=ts + 1000,
        )


@pytest.mark.unit
def test_verify_signature_missing_header() -> None:
    with pytest.raises(StripeSignatureError):
        verify_signature(raw_body=b"{}", header="", secret=SECRET)


@pytest.mark.unit
def test_verify_signature_malformed_header() -> None:
    with pytest.raises(StripeSignatureError):
        verify_signature(raw_body=b"{}", header="oops", secret=SECRET)


@pytest.mark.unit
def test_verify_signature_accepts_multiple_v1_signatures() -> None:
    raw = b'{"id":"evt_x"}'
    ts = 1_700_000_000
    good = _sign(raw, SECRET, ts).split(",")[-1]
    header = f"t={ts},v1=deadbeef,{good}"
    assert verify_signature(raw_body=raw, header=header, secret=SECRET, tolerance_seconds=0) == ts
