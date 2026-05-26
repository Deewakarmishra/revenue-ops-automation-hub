"""Tests for password hashing."""

from __future__ import annotations

import pytest

from revops_hub.security.passwords import hash_password, verify_password


@pytest.mark.unit
def test_hash_round_trip() -> None:
    hashed = hash_password("hunter2")
    assert hashed != "hunter2"
    assert verify_password("hunter2", hashed) is True
    assert verify_password("WRONG", hashed) is False
