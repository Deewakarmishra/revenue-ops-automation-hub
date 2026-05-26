"""Thread-safe ring buffer that records mock connector calls for the UI."""

from __future__ import annotations

import datetime as _dt
import threading
import uuid
from collections import deque
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Deque


@dataclass
class MockCall:
    timestamp: _dt.datetime
    tenant_id: uuid.UUID
    run_id: uuid.UUID
    step_id: str
    provider: str
    action: str
    params: dict[str, Any]
    result: dict[str, Any] = field(default_factory=dict)


class MockCallStore:
    """Tiny ring buffer (max 500 entries) for the operator console."""

    def __init__(self, capacity: int = 500) -> None:
        self._capacity = capacity
        self._calls: Deque[MockCall] = deque(maxlen=capacity)
        self._lock = threading.Lock()

    def record(self, call: MockCall) -> None:
        with self._lock:
            self._calls.append(call)

    def recent(self, limit: int = 50) -> list[MockCall]:
        with self._lock:
            return list(self._calls)[-limit:][::-1]

    def clear(self) -> None:
        with self._lock:
            self._calls.clear()


@lru_cache(maxsize=1)
def get_mock_store() -> MockCallStore:
    return MockCallStore()
