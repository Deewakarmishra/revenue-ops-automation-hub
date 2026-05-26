"""Liveness + readiness endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from revops_hub import __version__
from revops_hub.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}


@router.get("/readyz")
def readyz() -> dict:
    return {"status": "ok"}


@router.get("/version")
def version() -> dict:
    settings = get_settings()
    return {
        "version": __version__,
        "app_env": settings.app_env,
        "connector_mode": settings.connector_mode,
    }
