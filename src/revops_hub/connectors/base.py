"""Connector primitives shared by every provider integration."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from revops_hub.config import Settings, get_logger, get_settings
from revops_hub.connectors.mock_store import MockCallStore, get_mock_store


class ConnectorError(RuntimeError):
    """Raised by a connector action when it cannot complete successfully."""

    def __init__(self, message: str, *, retryable: bool = True, details: dict | None = None) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.details = details or {}


@dataclass
class ActionContext:
    """Runtime information available to every connector action."""

    tenant_id: uuid.UUID
    run_id: uuid.UUID
    step_id: str
    attempt: int
    settings: Settings = field(default_factory=get_settings)
    mock_store: MockCallStore = field(default_factory=get_mock_store)
    logger: Any = field(default_factory=lambda: get_logger("connector"))

    @property
    def is_mock(self) -> bool:
        return self.settings.is_mock


@dataclass
class ActionResult:
    """The output of an action — persisted onto the StepRun."""

    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    mocked: bool = False
    provider: str = ""
    action: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "mocked": self.mocked,
            "provider": self.provider,
            "action": self.action,
            "data": self.data,
        }


class ActionHandler(Protocol):
    """Signature every registered connector action must implement."""

    def __call__(self, params: dict[str, Any], ctx: ActionContext) -> ActionResult:  # pragma: no cover
        ...
