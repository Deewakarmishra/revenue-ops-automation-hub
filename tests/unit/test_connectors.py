"""Tests for connector actions in mock mode."""

from __future__ import annotations

import uuid

import pytest

import revops_hub.connectors  # noqa: F401 — populate registry
from revops_hub.connectors.base import ActionContext, ConnectorError
from revops_hub.connectors.mock_store import get_mock_store
from revops_hub.connectors.registry import get_action, list_actions


@pytest.fixture
def ctx() -> ActionContext:
    return ActionContext(
        tenant_id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        step_id="test_step",
        attempt=1,
    )


@pytest.mark.unit
def test_registry_lists_bundled_actions() -> None:
    keys = list_actions()
    assert "slack.post_message" in keys
    assert "hubspot.upsert_contact" in keys
    assert "email.send" in keys
    assert "http.request" in keys


@pytest.mark.unit
def test_slack_post_message_records_mock(ctx: ActionContext) -> None:
    handler = get_action("slack.post_message")
    result = handler({"text": "hi", "channel": "#x"}, ctx)
    assert result.ok and result.mocked
    assert get_mock_store().recent(1)[0].action == "post_message"


@pytest.mark.unit
def test_slack_post_message_missing_text(ctx: ActionContext) -> None:
    handler = get_action("slack.post_message")
    with pytest.raises(ConnectorError) as exc:
        handler({}, ctx)
    assert exc.value.retryable is False


@pytest.mark.unit
def test_hubspot_upsert_contact_records_mock(ctx: ActionContext) -> None:
    handler = get_action("hubspot.upsert_contact")
    result = handler({"email": "r@x.test", "lifecycle_stage": "customer"}, ctx)
    assert result.ok and result.mocked
    call = get_mock_store().recent(1)[0]
    assert call.params["email"] == "r@x.test"
    assert call.params["properties"]["lifecyclestage"] == "customer"


@pytest.mark.unit
def test_email_send_mock(ctx: ActionContext) -> None:
    handler = get_action("email.send")
    result = handler({"to": "r@x.test", "subject": "hi"}, ctx)
    assert result.ok and result.mocked


@pytest.mark.unit
def test_http_request_mock_returns_mocked_true(ctx: ActionContext) -> None:
    handler = get_action("http.request")
    result = handler({"url": "https://example.com", "method": "POST"}, ctx)
    assert result.ok and result.mocked
    assert result.data["method"] == "POST"


@pytest.mark.unit
def test_http_request_rejects_unknown_method(ctx: ActionContext) -> None:
    handler = get_action("http.request")
    with pytest.raises(ConnectorError):
        handler({"url": "https://x", "method": "TRACE"}, ctx)
