"""Stripe-compatible HMAC-SHA256 webhook signature verifier.

We re-implement the verification logic (rather than depend on the Stripe SDK)
so that the platform stays self-contained and the algorithm is auditable.
The format matches Stripe's ``Stripe-Signature`` header:

    t=<unix_ts>,v1=<hex_signature>[,v1=<hex_signature>...]

See: https://docs.stripe.com/webhooks/signatures
"""

from __future__ import annotations

import hashlib
import hmac
import time


class StripeSignatureError(ValueError):
    """Raised when a webhook signature cannot be verified."""


def _parse_header(header: str) -> tuple[int, list[str]]:
    pairs = [p.strip() for p in header.split(",") if p.strip()]
    timestamp: int | None = None
    signatures: list[str] = []
    for pair in pairs:
        if "=" not in pair:
            continue
        k, v = pair.split("=", 1)
        if k == "t":
            try:
                timestamp = int(v)
            except ValueError as exc:
                raise StripeSignatureError("Invalid timestamp in Stripe-Signature") from exc
        elif k == "v1":
            signatures.append(v)
    if timestamp is None:
        raise StripeSignatureError("Missing timestamp in Stripe-Signature")
    if not signatures:
        raise StripeSignatureError("No v1 signatures in Stripe-Signature")
    return timestamp, signatures


def _compute_signature(secret: str, timestamp: int, raw_body: bytes) -> str:
    payload = f"{timestamp}.".encode("utf-8") + raw_body
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def verify_signature(
    *,
    raw_body: bytes,
    header: str,
    secret: str,
    tolerance_seconds: int = 300,
    now: float | None = None,
) -> int:
    """Verify a Stripe-style signature header.

    Returns the parsed timestamp on success. Raises ``StripeSignatureError`` on
    any failure (missing parts, signature mismatch, timestamp outside tolerance).
    """

    if not header:
        raise StripeSignatureError("Missing Stripe-Signature header")
    timestamp, signatures = _parse_header(header)
    expected = _compute_signature(secret, timestamp, raw_body)
    if not any(hmac.compare_digest(expected, sig) for sig in signatures):
        raise StripeSignatureError("No matching v1 signature")
    current_time = now if now is not None else time.time()
    if tolerance_seconds and timestamp < current_time - tolerance_seconds:
        raise StripeSignatureError(
            f"Timestamp {timestamp} outside tolerance ({tolerance_seconds}s)"
        )
    return timestamp
