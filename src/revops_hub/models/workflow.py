"""Workflow definitions and immutable, versioned snapshots."""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from revops_hub.db.base import Base
from revops_hub.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from revops_hub.models.tenant import Tenant


class WorkflowDefinition(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A logical workflow (name + metadata). Versions hold the actual definition."""

    __tablename__ = "workflow_definitions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_workflow_definitions_tenant_name"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    is_enabled: Mapped[bool] = mapped_column(default=True, nullable=False)
    trigger_provider: Mapped[str | None] = mapped_column(String(64), index=True)
    trigger_event_type: Mapped[str | None] = mapped_column(String(120), index=True)

    tenant: Mapped[Tenant] = relationship(Tenant)
    versions: Mapped[list[WorkflowVersion]] = relationship(
        back_populates="definition",
        cascade="all, delete-orphan",
        order_by="WorkflowVersion.version_number.desc()",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<WorkflowDefinition {self.name}>"


class WorkflowVersion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable snapshot of a workflow definition (YAML + parsed JSON)."""

    __tablename__ = "workflow_versions"
    __table_args__ = (
        UniqueConstraint(
            "definition_id", "version_number", name="uq_workflow_versions_def_version"
        ),
    )

    definition_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("workflow_definitions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    yaml_source: Mapped[str] = mapped_column(Text, nullable=False)
    parsed_definition: Mapped[dict] = mapped_column(JSONB, nullable=False)
    is_current: Mapped[bool] = mapped_column(default=True, nullable=False)

    definition: Mapped[WorkflowDefinition] = relationship(back_populates="versions")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<WorkflowVersion {self.definition_id}#{self.version_number}>"
