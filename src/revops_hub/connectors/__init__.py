"""Connector framework + bundled provider integrations.

Importing this package registers all bundled actions on the global registry.
"""

# Side-effect imports — each module registers its actions on import.
from revops_hub.connectors import (
    email_provider,  # noqa: F401
    http_generic,  # noqa: F401
    hubspot,  # noqa: F401
    slack,  # noqa: F401
)
from revops_hub.connectors.base import (
    ActionContext,
    ActionHandler,
    ActionResult,
    ConnectorError,
)
from revops_hub.connectors.mock_store import MockCallStore, get_mock_store
from revops_hub.connectors.registry import (
    ActionNotFoundError,
    get_action,
    list_actions,
    register_action,
    registry,
)

__all__ = [
    "ActionContext",
    "ActionHandler",
    "ActionNotFoundError",
    "ActionResult",
    "ConnectorError",
    "MockCallStore",
    "get_action",
    "get_mock_store",
    "list_actions",
    "register_action",
    "registry",
]
