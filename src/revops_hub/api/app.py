"""FastAPI application factory."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from starlette.middleware.sessions import SessionMiddleware
from starlette.staticfiles import StaticFiles
from structlog.contextvars import bind_contextvars, clear_contextvars

# Importing connectors registers their actions on the global registry.
import revops_hub.connectors  # noqa: F401
from revops_hub.api.routers import auth as auth_router
from revops_hub.api.routers import console as console_router
from revops_hub.api.routers import health as health_router
from revops_hub.api.routers import webhooks as webhooks_router
from revops_hub.api.templating import templates
from revops_hub.config import configure_logging, get_logger, get_settings
from revops_hub.db.session import get_engine

_log = get_logger("api")


@asynccontextmanager
async def _lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(level=settings.log_level, fmt=settings.log_format)
    # Eagerly create engine so we fail fast on bad DB config.
    try:
        get_engine()
    except Exception as exc:  # noqa: BLE001
        _log.warning("db_engine_unavailable_at_startup", error=str(exc))
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(level=settings.log_level, fmt=settings.log_format)

    app = FastAPI(
        title="RevenueOps Automation Hub",
        version="0.1.0",
        description=(
            "Webhook-first multi-system automation platform. Mock-mode by default; "
            "set provider credentials in `.env` to flip on live calls."
        ),
        lifespan=_lifespan,
    )

    app.add_middleware(SessionMiddleware, secret_key=settings.session_secret or "dev-session-secret")

    @app.middleware("http")
    async def request_context_middleware(request: Request, call_next):  # type: ignore[override]
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        bind_contextvars(request_id=request_id, path=request.url.path, method=request.method)
        try:
            response: Response = await call_next(request)
            response.headers["x-request-id"] = request_id
            return response
        finally:
            clear_contextvars()

    # Mount static
    try:
        app.mount(
            "/static",
            StaticFiles(directory=str(_static_dir())),
            name="static",
        )
    except RuntimeError:  # pragma: no cover - directory missing only in some test setups
        pass

    # Expose templates globally for routers
    app.state.templates = templates

    app.include_router(health_router.router)
    app.include_router(webhooks_router.router)
    app.include_router(auth_router.router)
    app.include_router(console_router.router)
    return app


def _static_dir():
    from pathlib import Path

    return Path(__file__).parent / "static"
