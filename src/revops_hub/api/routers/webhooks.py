"""Inbound webhook ingestion endpoints.

We deliberately read the raw request body once for both signature
verification and persistence — frameworks that re-parse the body break
HMAC verification.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request, status
from sqlalchemy import select

from revops_hub.api.dependencies import DBSession
from revops_hub.api.services import ingest_event
from revops_hub.config import get_logger, get_settings
from revops_hub.connectors.stripe_signature import StripeSignatureError, verify_signature
from revops_hub.models.tenant import Tenant
from revops_hub.queue.jobs import enqueue_event_processing

_log = get_logger("webhooks")
router = APIRouter(prefix="/v1/webhooks", tags=["webhooks"])


def _resolve_tenant(session, slug: str) -> Tenant:
    tenant = session.scalar(select(Tenant).where(Tenant.slug == slug, Tenant.is_active.is_(True)))
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown tenant: {slug}")
    return tenant


def _enqueue_safely(event_id: uuid.UUID) -> bool:
    try:
        enqueue_event_processing(event_id)
        return True
    except Exception as exc:  # noqa: BLE001
        _log.warning("enqueue_failed", event_id=str(event_id), error=str(exc))
        return False


@router.post("/{tenant_slug}/stripe", status_code=status.HTTP_200_OK)
async def stripe_webhook(
    request: Request,
    session: DBSession,
    tenant_slug: str,
    stripe_signature: str | None = Header(default=None, alias="Stripe-Signature"),
) -> dict[str, Any]:
    """Receive a Stripe webhook, verify the signature, persist, enqueue."""

    settings = get_settings()
    raw = await request.body()
    tenant = _resolve_tenant(session, tenant_slug)

    signature_verified = False
    if settings.stripe_webhook_secret and not settings.stripe_webhook_secret.startswith("__PLACEHOLDER__"):
        try:
            verify_signature(
                raw_body=raw,
                header=stripe_signature or "",
                secret=settings.stripe_webhook_secret,
                tolerance_seconds=settings.stripe_signature_tolerance_seconds,
            )
            signature_verified = True
        except StripeSignatureError as exc:
            _log.warning("stripe_signature_failed", error=str(exc), tenant=tenant_slug)
            raise HTTPException(status_code=400, detail=f"Invalid signature: {exc}") from exc
    else:
        _log.info("stripe_signature_skipped_placeholder_secret", tenant=tenant_slug)

    try:
        payload = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Body is not valid JSON") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Top-level JSON must be an object")

    event_type = str(payload.get("type") or "unknown")
    idem = str(payload.get("id") or uuid.uuid4())

    result = ingest_event(
        session,
        tenant_id=tenant.id,
        provider="stripe",
        event_type=event_type,
        idempotency_key=idem,
        raw_payload=payload,
        headers={"stripe-signature": stripe_signature or ""},
        signature_verified=signature_verified,
    )
    session.commit()

    enqueued = False
    if result.created:
        enqueued = _enqueue_safely(result.event_id)

    return {
        "received": True,
        "event_id": str(result.event_id),
        "duplicate": not result.created,
        "enqueued": enqueued,
    }


@router.post("/{tenant_slug}/{provider}", status_code=status.HTTP_200_OK)
async def generic_webhook(
    request: Request,
    session: DBSession,
    tenant_slug: str,
    provider: str,
    x_event_type: str | None = Header(default=None, alias="X-Event-Type"),
    x_idempotency_key: str | None = Header(default=None, alias="X-Idempotency-Key"),
) -> dict[str, Any]:
    """Generic JSON webhook receiver for non-Stripe providers / internal triggers."""

    if provider == "stripe":
        raise HTTPException(status_code=400, detail="Use /stripe endpoint for Stripe events")
    raw = await request.body()
    try:
        payload = json.loads(raw) if raw else {}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Body is not valid JSON") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Top-level JSON must be an object")

    tenant = _resolve_tenant(session, tenant_slug)
    event_type = x_event_type or str(payload.get("event_type") or payload.get("type") or "unknown")
    idem = x_idempotency_key or str(payload.get("id") or uuid.uuid4())

    result = ingest_event(
        session,
        tenant_id=tenant.id,
        provider=provider,
        event_type=event_type,
        idempotency_key=idem,
        raw_payload=payload,
    )
    session.commit()

    enqueued = False
    if result.created:
        enqueued = _enqueue_safely(result.event_id)

    return {
        "received": True,
        "event_id": str(result.event_id),
        "duplicate": not result.created,
        "enqueued": enqueued,
    }
