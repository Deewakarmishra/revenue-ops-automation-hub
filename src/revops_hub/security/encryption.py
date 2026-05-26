"""Symmetric encryption for connector credentials.

Uses Fernet (AES-128-CBC + HMAC-SHA256) from the ``cryptography`` package.
The key is read from ``FERNET_KEY`` in settings. When the placeholder value
is left in place (dev / demo), a deterministic key is derived from the
session secret so the platform still boots without manual key setup —
production deployments MUST set a real key.
"""

from __future__ import annotations

import base64
import hashlib
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from revops_hub.config import Settings, get_settings

_PLACEHOLDER = "__PLACEHOLDER__"


def _derive_fallback_key(seed: str) -> bytes:
    """Derive a 32-byte URL-safe base64 key from a seed string (dev only)."""

    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


class CredentialCipher:
    """Thin wrapper around ``cryptography.fernet.Fernet``."""

    def __init__(self, key: bytes) -> None:
        self._fernet = Fernet(key)

    def encrypt(self, plaintext: str) -> str:
        token = self._fernet.encrypt(plaintext.encode("utf-8"))
        return token.decode("utf-8")

    def decrypt(self, token: str) -> str:
        try:
            value = self._fernet.decrypt(token.encode("utf-8"))
        except InvalidToken as exc:  # pragma: no cover - defensive
            raise ValueError("Cannot decrypt value — invalid Fernet token") from exc
        return value.decode("utf-8")


@lru_cache(maxsize=1)
def get_cipher(settings: Settings | None = None) -> CredentialCipher:
    """Return a process-wide cipher built from the configured key."""

    s = settings or get_settings()
    raw = s.fernet_key
    if not raw or raw == _PLACEHOLDER:
        # Fallback: derive a deterministic key from the session secret so dev
        # boots without manual key generation. Logged as a warning by callers.
        key = _derive_fallback_key(s.session_secret or "revops-dev-fallback-seed")
    else:
        key = raw.encode("utf-8") if isinstance(raw, str) else raw
    return CredentialCipher(key)


def encrypt_value(plaintext: str) -> str:
    return get_cipher().encrypt(plaintext)


def decrypt_value(token: str) -> str:
    return get_cipher().decrypt(token)


def mask_secret(value: str | None, *, show: int = 4) -> str:
    """Return a masked representation safe for UI/logs."""

    if not value:
        return ""
    cleaned = value.strip()
    if len(cleaned) <= show:
        return "*" * len(cleaned)
    return f"{'*' * (len(cleaned) - show)}{cleaned[-show:]}"
