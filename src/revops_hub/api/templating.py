"""Shared Jinja2Templates instance for the operator console."""

from __future__ import annotations

from pathlib import Path

from fastapi.templating import Jinja2Templates

TEMPLATES_DIR = Path(__file__).parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def humanize_duration_ms(value) -> str:
    try:
        ms = int(value)
    except (TypeError, ValueError):
        return "-"
    if ms < 1000:
        return f"{ms} ms"
    return f"{ms / 1000:.2f} s"


templates.env.filters["humanize_duration_ms"] = humanize_duration_ms
