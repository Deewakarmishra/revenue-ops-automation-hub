"""Registry mapping ``<provider>.<action>`` strings to handler callables."""

from __future__ import annotations

from collections.abc import Callable

from revops_hub.connectors.base import ActionHandler


class ActionNotFoundError(KeyError):
    """Raised when an unknown ``<provider>.<action>`` reference is invoked."""


class _Registry:
    def __init__(self) -> None:
        self._actions: dict[str, ActionHandler] = {}

    def register(self, key: str, handler: ActionHandler) -> None:
        if key in self._actions:
            raise ValueError(f"Action already registered: {key}")
        self._actions[key] = handler

    def get(self, key: str) -> ActionHandler:
        try:
            return self._actions[key]
        except KeyError as exc:
            raise ActionNotFoundError(key) from exc

    def list_keys(self) -> list[str]:
        return sorted(self._actions)


registry = _Registry()


def register_action(key: str) -> Callable[[ActionHandler], ActionHandler]:
    """Decorator: register the wrapped function under ``key``."""

    def _decorator(fn: ActionHandler) -> ActionHandler:
        registry.register(key, fn)
        return fn

    return _decorator


def get_action(key: str) -> ActionHandler:
    return registry.get(key)


def list_actions() -> list[str]:
    return registry.list_keys()
