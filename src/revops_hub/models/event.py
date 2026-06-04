"""Inbound event records (idempotent, provider-tagged)."""

from __future__ import annotations

import enum
import uuid

from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from revops_hub.db.base import Base
from revops_hub.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from revops_hub.models.tenant import Tenant


class EventStatus(str, enum.Enum):
    RECEIVED = "received"
    QUEUED = "queued"
    PROCESSING = "processing"
    PROCESSED = "processed"
    DUPLICATE = "duplicate"
    FAILED = "failed"
    DEAD_LETTERED = "dead_lettered"


class Event(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A single inbound webhook/event payload."""

    __tablename__ = "events"
    __table_args__ = (
        UniqueConstraint("tenant_id", "provider", "idempotency_key", name="uq_events_tenant_provider_idem"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    status: Mapped[EventStatus] = mapped_column(
        SAEnum(EventStatus, name="event_status"),
        default=EventStatus.RECEIVED,
        nullable=False,
        index=True,
    )
    raw_payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    headers: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    signature_verified: Mapped[bool] = mapped_column(default=False, nullable=False)

    tenant: Mapped[Tenant] = relationship(Tenant)
    runs: Mapped[list[WorkflowRun]] = relationship(  # noqa: F821 - forward ref
        back_populates="event",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Event {self.provider}/{self.event_type}#{self.idempotency_key}>"


# late import to avoid circular import at module load
from revops_hub.models.run import WorkflowRun  # noqa: E402, F401
