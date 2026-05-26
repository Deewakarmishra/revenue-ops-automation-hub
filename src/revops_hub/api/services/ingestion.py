"""Event ingestion service.

Persists an event idempotently and enqueues processing. The DB unique
constraint on (tenant_id, provider, idempotency_key) makes the ingestion
genuinely idempotent — concurrent duplicate deliveries collapse to a
single row.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from revops_hub.config import get_logger
from revops_hub.models.event import Event, EventStatus

_log = get_logger("ingestion")


@dataclass
class IngestionResult:
    event_id: uuid.UUID
    created: bool
    status: EventStatus


def ingest_event(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    provider: str,
    event_type: str,
    idempotency_key: str,
    raw_payload: dict[str, Any],
    headers: dict[str, str] | None = None,
    signature_verified: bool = False,
) -> IngestionResult:
    """Persist an event idempotently.

    Returns ``created=True`` for fresh events and ``created=False`` for
    duplicates (which the caller should still ACK with 200 to satisfy
    Stripe / other webhook senders).
    """

    headers = headers or {}
    event = Event(
        tenant_id=tenant_id,
        provider=provider,
        event_type=event_type,
        idempotency_key=idempotency_key,
        raw_payload=raw_payload,
        headers=headers,
        status=EventStatus.QUEUED,
        signature_verified=signature_verified,
    )
    session.add(event)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        existing = session.scalar(
            select(Event).where(
                Event.tenant_id == tenant_id,
                Event.provider == provider,
                Event.idempotency_key == idempotency_key,
            )
        )
        assert existing is not None, "Integrity error without matching row"
        _log.info(
            "ingest_event_duplicate",
            provider=provider,
            event_type=event_type,
            idempotency_key=idempotency_key,
            event_id=str(existing.id),
        )
        return IngestionResult(event_id=existing.id, created=False, status=existing.status)

    _log.info(
        "ingest_event_persisted",
        provider=provider,
        event_type=event_type,
        idempotency_key=idempotency_key,
        event_id=str(event.id),
    )
    return IngestionResult(event_id=event.id, created=True, status=event.status)
