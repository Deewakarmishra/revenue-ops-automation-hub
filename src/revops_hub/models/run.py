"""Workflow run + per-step run records."""

from __future__ import annotations

import datetime as _dt
import enum
import uuid

from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from revops_hub.db.base import Base
from revops_hub.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class RunStatus(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    DEAD_LETTERED = "dead_lettered"


class StepStatus(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"
    RETRY = "retry"


class WorkflowRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One execution of one workflow version against one event."""

    __tablename__ = "workflow_runs"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True
    )
    workflow_version_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("workflow_versions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    workflow_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    status: Mapped[RunStatus] = mapped_column(
        SAEnum(RunStatus, name="run_status"), default=RunStatus.PENDING, nullable=False, index=True
    )
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    started_at: Mapped[_dt.datetime | None] = mapped_column()
    finished_at: Mapped[_dt.datetime | None] = mapped_column()
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    error_message: Mapped[str | None] = mapped_column(Text)
    context: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)

    event: Mapped[Event] = relationship(back_populates="runs")  # noqa: F821
    step_runs: Mapped[list[StepRun]] = relationship(
        back_populates="workflow_run",
        cascade="all, delete-orphan",
        order_by="StepRun.step_index",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<WorkflowRun {self.workflow_name} {self.status}>"


class StepRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One execution of one step within a workflow run."""

    __tablename__ = "step_runs"

    workflow_run_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("workflow_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    step_index: Mapped[int] = mapped_column(Integer, nullable=False)
    step_id: Mapped[str] = mapped_column(String(120), nullable=False)
    uses: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[StepStatus] = mapped_column(
        SAEnum(StepStatus, name="step_status"), default=StepStatus.PENDING, nullable=False, index=True
    )
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    started_at: Mapped[_dt.datetime | None] = mapped_column()
    finished_at: Mapped[_dt.datetime | None] = mapped_column()
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    rendered_input: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    output: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)

    workflow_run: Mapped[WorkflowRun] = relationship(back_populates="step_runs")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<StepRun {self.step_id} {self.status}>"


# late import for Event back_populates resolution
from revops_hub.models.event import Event  # noqa: E402, F401
