"""HubSpot CRM connector — upsert_contact action with mock fallback."""

from __future__ import annotations

import datetime as _dt
from typing import Any

import httpx

from revops_hub.connectors.base import ActionContext, ActionResult, ConnectorError
from revops_hub.connectors.mock_store import MockCall
from revops_hub.connectors.registry import register_action

PROVIDER = "hubspot"


@register_action("hubspot.upsert_contact")
def upsert_contact(params: dict[str, Any], ctx: ActionContext) -> ActionResult:
    """Idempotent upsert against the HubSpot Contacts API.

    Required: ``email``. Optional: ``properties`` (dict), ``lifecycle_stage``.
    """

    email = params.get("email")
    if not email:
        raise ConnectorError("hubspot.upsert_contact requires `email`", retryable=False)
    properties: dict[str, Any] = dict(params.get("properties") or {})
    properties.setdefault("email", email)
    if lifecycle := params.get("lifecycle_stage"):
        properties["lifecyclestage"] = lifecycle

    if ctx.is_mock or ctx.settings.hubspot_private_app_token.startswith("__PLACEHOLDER__"):
        ctx.mock_store.record(
            MockCall(
                timestamp=_dt.datetime.now(_dt.timezone.utc),
                tenant_id=ctx.tenant_id,
                run_id=ctx.run_id,
                step_id=ctx.step_id,
                provider=PROVIDER,
                action="upsert_contact",
                params={"email": email, "properties": properties},
                result={"ok": True, "mocked": True, "hubspot_id": f"mock_{abs(hash(email)) % 10_000_000}"},
            )
        )
        ctx.logger.info("hubspot_upsert_contact_mocked", email=email)
        return ActionResult(
            ok=True, mocked=True, provider=PROVIDER, action="upsert_contact",
            data={"email": email, "properties": properties, "mocked": True},
        )

    headers = {
        "Authorization": f"Bearer {ctx.settings.hubspot_private_app_token}",
        "Content-Type": "application/json",
    }
    base = ctx.settings.hubspot_base_url.rstrip("/")
    body = {"properties": properties}
    # Try idempotent PATCH by email, fall back to POST create.
    try:
        patch_url = f"{base}/crm/v3/objects/contacts/{email}?idProperty=email"
        resp = httpx.patch(patch_url, json=body, headers=headers, timeout=15.0)
        if resp.status_code == 404:
            resp = httpx.post(
                f"{base}/crm/v3/objects/contacts", json=body, headers=headers, timeout=15.0
            )
    except httpx.HTTPError as exc:
        raise ConnectorError(f"HubSpot request failed: {exc}", retryable=True) from exc
    if resp.status_code >= 500:
        raise ConnectorError(f"HubSpot {resp.status_code}: {resp.text[:200]}", retryable=True)
    if resp.status_code >= 400:
        raise ConnectorError(
            f"HubSpot {resp.status_code}: {resp.text[:200]}",
            retryable=False,
            details={"status": resp.status_code},
        )
    return ActionResult(
        ok=True, provider=PROVIDER, action="upsert_contact",
        data={"email": email, "status": resp.status_code, "response": resp.json()},
    )
