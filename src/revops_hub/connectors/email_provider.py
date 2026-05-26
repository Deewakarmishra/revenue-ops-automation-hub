"""Transactional email connector — mock | SendGrid | Resend."""

from __future__ import annotations

import datetime as _dt
from typing import Any

import httpx

from revops_hub.connectors.base import ActionContext, ActionResult, ConnectorError
from revops_hub.connectors.mock_store import MockCall
from revops_hub.connectors.registry import register_action

PROVIDER = "email"


def _record_mock(ctx: ActionContext, to: str, subject: str, template: str | None, body: str | None) -> ActionResult:
    ctx.mock_store.record(
        MockCall(
            timestamp=_dt.datetime.now(_dt.timezone.utc),
            tenant_id=ctx.tenant_id,
            run_id=ctx.run_id,
            step_id=ctx.step_id,
            provider=PROVIDER,
            action="send",
            params={"to": to, "subject": subject, "template": template},
            result={"ok": True, "mocked": True, "message_id": f"mock_{abs(hash(to + subject))}"},
        )
    )
    ctx.logger.info("email_send_mocked", to=to, subject=subject)
    return ActionResult(
        ok=True, mocked=True, provider=PROVIDER, action="send",
        data={"to": to, "subject": subject, "template": template, "body": body, "mocked": True},
    )


def _send_sendgrid(ctx: ActionContext, *, to: str, subject: str, body: str) -> ActionResult:
    url = "https://api.sendgrid.com/v3/mail/send"
    headers = {
        "Authorization": f"Bearer {ctx.settings.email_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "personalizations": [{"to": [{"email": to}]}],
        "from": {"email": ctx.settings.email_from_address, "name": ctx.settings.email_from_name},
        "subject": subject,
        "content": [{"type": "text/plain", "value": body}],
    }
    try:
        resp = httpx.post(url, json=payload, headers=headers, timeout=15.0)
    except httpx.HTTPError as exc:
        raise ConnectorError(f"SendGrid request failed: {exc}", retryable=True) from exc
    if resp.status_code >= 500:
        raise ConnectorError(f"SendGrid {resp.status_code}: {resp.text[:200]}", retryable=True)
    if resp.status_code >= 400:
        raise ConnectorError(
            f"SendGrid {resp.status_code}: {resp.text[:200]}", retryable=False,
            details={"status": resp.status_code},
        )
    return ActionResult(
        ok=True, provider=PROVIDER, action="send",
        data={"to": to, "status": resp.status_code, "provider": "sendgrid"},
    )


def _send_resend(ctx: ActionContext, *, to: str, subject: str, body: str) -> ActionResult:
    url = "https://api.resend.com/emails"
    headers = {
        "Authorization": f"Bearer {ctx.settings.email_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "from": f"{ctx.settings.email_from_name} <{ctx.settings.email_from_address}>",
        "to": [to],
        "subject": subject,
        "text": body,
    }
    try:
        resp = httpx.post(url, json=payload, headers=headers, timeout=15.0)
    except httpx.HTTPError as exc:
        raise ConnectorError(f"Resend request failed: {exc}", retryable=True) from exc
    if resp.status_code >= 500:
        raise ConnectorError(f"Resend {resp.status_code}: {resp.text[:200]}", retryable=True)
    if resp.status_code >= 400:
        raise ConnectorError(
            f"Resend {resp.status_code}: {resp.text[:200]}", retryable=False,
            details={"status": resp.status_code},
        )
    return ActionResult(
        ok=True, provider=PROVIDER, action="send",
        data={"to": to, "status": resp.status_code, "provider": "resend", "response": resp.json()},
    )


@register_action("email.send")
def send(params: dict[str, Any], ctx: ActionContext) -> ActionResult:
    """Send a transactional email.

    Required: ``to``, ``subject``. Optional: ``template``, ``body``.
    When a template is provided, the body falls back to a synthesized string —
    template rendering is a future enhancement.
    """

    to = params.get("to")
    subject = params.get("subject") or f"[{params.get('template', 'notification')}]"
    template = params.get("template")
    body = params.get("body") or f"Template `{template}` — payload: {params}"
    if not to:
        raise ConnectorError("email.send requires `to`", retryable=False)

    api_key_missing = ctx.settings.email_api_key.startswith("__PLACEHOLDER__")
    if ctx.is_mock or ctx.settings.email_provider == "mock" or api_key_missing:
        return _record_mock(ctx, to=to, subject=subject, template=template, body=body)

    if ctx.settings.email_provider == "sendgrid":
        return _send_sendgrid(ctx, to=to, subject=subject, body=body)
    if ctx.settings.email_provider == "resend":
        return _send_resend(ctx, to=to, subject=subject, body=body)
    raise ConnectorError(
        f"Unknown email provider: {ctx.settings.email_provider}", retryable=False,
    )
