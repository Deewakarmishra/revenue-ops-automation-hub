"""Shared pytest fixtures."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator

import pytest

from revops_hub.config import get_settings
from revops_hub.connectors.mock_store import get_mock_store
from revops_hub.security.encryption import get_cipher


@pytest.fixture(autouse=True)
def _reset_caches() -> Iterator[None]:
    """Ensure each test starts with a clean settings cache + cipher + mock store."""

    get_settings.cache_clear()
    get_cipher.cache_clear()
    get_mock_store().clear()
    yield
    get_mock_store().clear()


@pytest.fixture
def fixed_uuid() -> uuid.UUID:
    return uuid.UUID("00000000-0000-0000-0000-000000000001")


def _postgres_url() -> str | None:
    """Return a Postgres URL for integration tests if one is configured."""

    return os.environ.get("REVOPS_TEST_POSTGRES_URL")


@pytest.fixture
def pg_engine():
    """Provide a Postgres engine when REVOPS_TEST_POSTGRES_URL is set; otherwise skip."""

    url = _postgres_url()
    if not url:
        pytest.skip("Set REVOPS_TEST_POSTGRES_URL to enable integration tests.")
    from sqlalchemy import create_engine

    import revops_hub.models  # noqa: F401 — registers all tables
    from revops_hub.db.base import Base

    engine = create_engine(url, future=True)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()
