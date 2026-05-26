"""Jinja2-based parameter rendering for workflow steps."""

from __future__ import annotations

from typing import Any

from jinja2 import StrictUndefined
from jinja2.exceptions import TemplateError
from jinja2.sandbox import SandboxedEnvironment

_env = SandboxedEnvironment(
    autoescape=False,
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)


class RenderError(ValueError):
    """Raised when a Jinja2 template cannot be rendered."""


def render_string(template: str, context: dict[str, Any]) -> Any:
    """Render a string template against ``context``.

    Returns the rendered string; callers may post-process to coerce
    obvious numeric/boolean values.
    """

    try:
        rendered = _env.from_string(template).render(**context)
    except TemplateError as exc:
        raise RenderError(f"Template error: {exc}") from exc
    return rendered


def _render_value(value: Any, context: dict[str, Any]) -> Any:
    if isinstance(value, str):
        if "{{" in value or "{%" in value:
            return render_string(value, context)
        return value
    if isinstance(value, list):
        return [_render_value(v, context) for v in value]
    if isinstance(value, dict):
        return {k: _render_value(v, context) for k, v in value.items()}
    return value


def render_params(params: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    """Recursively render every string value in ``params`` against ``context``."""

    return {k: _render_value(v, context) for k, v in params.items()}


def evaluate_condition(expression: str | None, context: dict[str, Any]) -> bool:
    """Evaluate a ``when:`` expression as a Jinja2 expression and coerce to bool."""

    if not expression:
        return True
    try:
        compiled = _env.compile_expression(expression)
    except TemplateError as exc:
        raise RenderError(f"Template error: {exc}") from exc
    try:
        result = compiled(**context)
    except Exception as exc:  # noqa: BLE001 — surface as RenderError
        raise RenderError(f"Template error: {exc}") from exc
    return bool(result)
