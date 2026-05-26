"""Tests for Fernet encryption helpers."""

from __future__ import annotations

import pytest

from revops_hub.security.encryption import decrypt_value, encrypt_value, mask_secret


@pytest.mark.unit
def test_round_trip_short_value() -> None:
    token = encrypt_value("hunter2")
    assert token != "hunter2"
    assert decrypt_value(token) == "hunter2"


@pytest.mark.unit
def test_round_trip_long_unicode_value() -> None:
    secret = "🔐-very-long-secret-value-with-utf8-✓-chars"
    token = encrypt_value(secret)
    assert decrypt_value(token) == secret


@pytest.mark.unit
def test_mask_secret_short() -> None:
    assert mask_secret("abc") == "***"


@pytest.mark.unit
def test_mask_secret_long_keeps_suffix() -> None:
    assert mask_secret("sk_live_abcdef123456") == "****************3456"


@pytest.mark.unit
def test_mask_secret_empty() -> None:
    assert mask_secret("") == ""
    assert mask_secret(None) == ""
