"""Dead-letter queue records for events/runs that exhausted retries."""

from __future__ import annotations

import datetime as _dt
import uuid

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from revops_hub.db.base import Base
from revops_hub.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class DeadLetterEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A failed event or workflow run that requires operator action."""

    __tablename__ = "dead_letter_events"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("events.id", ondelete="SET NULL"), index=True
    )
    workflow_run_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workflow_runs.id", ondelete="SET NULL"), index=True
    )
    reason: Mapped[str] = mapped_column(String(200), nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_attempt_at: Mapped[_dt.datetime | None] = mapped_column()
    payload: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    resolved_at: Mapped[_dt.datetime | None] = mapped_column()
    resolution_note: Mapped[str | None] = mapped_column(Text)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<DeadLetterEvent {self.reason}>"
