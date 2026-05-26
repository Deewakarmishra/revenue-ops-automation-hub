"""Slack incoming-webhook connector with a mock fallback."""

from __future__ import annotations

import datetime as _dt
from typing import Any

import httpx

from revops_hub.connectors.base import ActionContext, ActionResult, ConnectorError
from revops_hub.connectors.mock_store import MockCall
from revops_hub.connectors.registry import register_action

PROVIDER = "slack"


@register_action("slack.post_message")
def post_message(params: dict[str, Any], ctx: ActionContext) -> ActionResult:
    """Post a message to a Slack channel via incoming webhook.

    Expected ``params`` keys: ``text`` (required), ``channel`` (optional).
    In mock mode, no HTTP call is made; the call is recorded to the mock store.
    """

    text = params.get("text")
    if not text:
        raise ConnectorError("slack.post_message requires `text`", retryable=False)
    channel = params.get("channel") or ctx.settings.slack_default_channel

    if ctx.is_mock or ctx.settings.slack_webhook_url.startswith("__PLACEHOLDER__"):
        ctx.mock_store.record(
            MockCall(
                timestamp=_dt.datetime.now(_dt.timezone.utc),
                tenant_id=ctx.tenant_id,
                run_id=ctx.run_id,
                step_id=ctx.step_id,
                provider=PROVIDER,
                action="post_message",
                params={"channel": channel, "text": text},
                result={"ok": True, "mocked": True},
            )
        )
        ctx.logger.info("slack_post_message_mocked", channel=channel)
        return ActionResult(
            ok=True, mocked=True, provider=PROVIDER, action="post_message",
            data={"channel": channel, "text": text, "mocked": True},
        )

    payload = {"text": text, "channel": channel}
    try:
        resp = httpx.post(ctx.settings.slack_webhook_url, json=payload, timeout=10.0)
    except httpx.HTTPError as exc:
        raise ConnectorError(f"Slack request failed: {exc}", retryable=True) from exc
    if resp.status_code >= 500:
        raise ConnectorError(f"Slack {resp.status_code}: {resp.text[:200]}", retryable=True)
    if resp.status_code >= 400:
        raise ConnectorError(
            f"Slack {resp.status_code}: {resp.text[:200]}",
            retryable=False,
            details={"status": resp.status_code},
        )
    return ActionResult(
        ok=True, provider=PROVIDER, action="post_message",
        data={"channel": channel, "status": resp.status_code},
    )
