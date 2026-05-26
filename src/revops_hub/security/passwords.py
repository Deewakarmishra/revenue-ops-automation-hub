"""Bcrypt password hashing wrappers.

Uses ``bcrypt`` directly with a SHA-256 + base64 pre-hash so passwords
longer than the bcrypt 72-byte limit are handled safely (and so we are
not tied to passlib version compatibility with newer bcrypt releases).
"""

from __future__ import annotations

import base64
import hashlib

import bcrypt

_ROUNDS = 12


def _prehash(plain: str) -> bytes:
    """SHA-256 + base64 pre-hash so the input is always 44 bytes (well under 72)."""

    digest = hashlib.sha256(plain.encode("utf-8")).digest()
    return base64.b64encode(digest)


def hash_password(plain: str) -> str:
    salt = bcrypt.gensalt(rounds=_ROUNDS)
    return bcrypt.hashpw(_prehash(plain), salt).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(_prehash(plain), hashed.encode("utf-8"))
    except ValueError:
        return False
