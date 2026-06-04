"""Connector account — encrypted credentials for an external provider."""

from __future__ import annotations

import json
import uuid

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from revops_hub.db.base import Base
from revops_hub.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from revops_hub.models.tenant import Tenant
from revops_hub.security.encryption import decrypt_value, encrypt_value, mask_secret


class ConnectorAccount(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Stores encrypted credentials for one provider (stripe, slack, hubspot, ...)."""

    __tablename__ = "connector_accounts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "provider", "name", name="uq_connector_accounts_tenant_provider_name"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    # encrypted JSON blob containing credentials and per-account config
    encrypted_payload: Mapped[str] = mapped_column(Text, nullable=False)
    # public, non-secret metadata (e.g. account id, webhook url path) — safe for UI
    public_metadata: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(default=True, nullable=False)

    tenant: Mapped[Tenant] = relationship(Tenant)

    # ---- helpers ----

    def set_credentials(self, payload: dict) -> None:
        """Encrypt + persist the credential payload."""

        self.encrypted_payload = encrypt_value(json.dumps(payload, sort_keys=True))

    def get_credentials(self) -> dict:
        """Decrypt and return the credential payload."""

        if not self.encrypted_payload:
            return {}
        return json.loads(decrypt_value(self.encrypted_payload))

    def masked_credentials(self) -> dict:
        """Return a UI-safe representation: every value is masked."""

        return {k: mask_secret(str(v)) for k, v in self.get_credentials().items()}

    def __repr__(self) -> str:  # pragma: no cover
        return f"<ConnectorAccount {self.provider}/{self.name}>"
