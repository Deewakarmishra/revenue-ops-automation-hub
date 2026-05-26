"""Generic HTTP connector — call any REST endpoint from a workflow."""

from __future__ import annotations

import datetime as _dt
from typing import Any

import httpx

from revops_hub.connectors.base import ActionContext, ActionResult, ConnectorError
from revops_hub.connectors.mock_store import MockCall
from revops_hub.connectors.registry import register_action

PROVIDER = "http"
_ALLOWED_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}


@register_action("http.request")
def request(params: dict[str, Any], ctx: ActionContext) -> ActionResult:
    """Issue an HTTP request.

    Required: ``url``. Optional: ``method`` (default ``POST``), ``json``,
    ``headers``, ``params``.
    """

    url = params.get("url")
    if not url:
        raise ConnectorError("http.request requires `url`", retryable=False)
    method = (params.get("method") or "POST").upper()
    if method not in _ALLOWED_METHODS:
        raise ConnectorError(f"Unsupported HTTP method: {method}", retryable=False)
    json_body = params.get("json")
    headers = params.get("headers") or {}
    query = params.get("params") or {}

    if ctx.is_mock:
        ctx.mock_store.record(
            MockCall(
                timestamp=_dt.datetime.now(_dt.timezone.utc),
                tenant_id=ctx.tenant_id,
                run_id=ctx.run_id,
                step_id=ctx.step_id,
                provider=PROVIDER,
                action="request",
                params={"method": method, "url": url, "json": json_body},
                result={"ok": True, "mocked": True},
            )
        )
        ctx.logger.info("http_request_mocked", method=method, url=url)
        return ActionResult(
            ok=True, mocked=True, provider=PROVIDER, action="request",
            data={"method": method, "url": url, "mocked": True},
        )

    try:
        resp = httpx.request(
            method, url, json=json_body, headers=headers, params=query, timeout=20.0
        )
    except httpx.HTTPError as exc:
        raise ConnectorError(f"HTTP request failed: {exc}", retryable=True) from exc
    if resp.status_code >= 500:
        raise ConnectorError(
            f"HTTP {resp.status_code}: {resp.text[:200]}",
            retryable=True,
            details={"status": resp.status_code},
        )
    if resp.status_code >= 400:
        raise ConnectorError(
            f"HTTP {resp.status_code}: {resp.text[:200]}",
            retryable=False,
            details={"status": resp.status_code},
        )
    try:
        body: Any = resp.json()
    except ValueError:
        body = resp.text
    return ActionResult(
        ok=True, provider=PROVIDER, action="request",
        data={"method": method, "url": url, "status": resp.status_code, "body": body},
    )
