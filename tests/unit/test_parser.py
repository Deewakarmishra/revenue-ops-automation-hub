"""Tests for the workflow YAML parser + schema."""

from __future__ import annotations

import pytest

from revops_hub.workflows.parser import (
    WorkflowParseError,
    content_hash,
    parse_workflow_dict,
    parse_workflow_yaml,
)

_VALID_YAML = """
name: payment_ok
trigger:
  provider: stripe
  event_type: checkout.session.completed
steps:
  - id: notify
    uses: slack.post_message
    with:
      text: hi
"""


@pytest.mark.unit
def test_parse_valid_yaml() -> None:
    schema = parse_workflow_yaml(_VALID_YAML)
    assert schema.name == "payment_ok"
    assert schema.trigger.provider == "stripe"
    assert len(schema.steps) == 1
    assert schema.steps[0].uses == "slack.post_message"
    assert schema.retry.max_attempts == 3


@pytest.mark.unit
def test_parse_invalid_name() -> None:
    bad = _VALID_YAML.replace("name: payment_ok", "name: 1bad name!")
    with pytest.raises(WorkflowParseError):
        parse_workflow_yaml(bad)


@pytest.mark.unit
def test_parse_invalid_uses_pattern() -> None:
    bad = _VALID_YAML.replace("slack.post_message", "slackpostmessage")
    with pytest.raises(WorkflowParseError):
        parse_workflow_yaml(bad)


@pytest.mark.unit
def test_parse_duplicate_step_ids() -> None:
    data = {
        "name": "wf",
        "trigger": {"provider": "stripe", "event_type": "x"},
        "steps": [
            {"id": "a", "uses": "slack.post_message", "with": {"text": "1"}},
            {"id": "a", "uses": "slack.post_message", "with": {"text": "2"}},
        ],
    }
    with pytest.raises(WorkflowParseError):
        parse_workflow_dict(data)


@pytest.mark.unit
def test_parse_no_steps() -> None:
    data = {"name": "wf", "trigger": {"provider": "stripe", "event_type": "x"}, "steps": []}
    with pytest.raises(WorkflowParseError):
        parse_workflow_dict(data)


@pytest.mark.unit
def test_parse_unknown_field_rejected() -> None:
    data = {
        "name": "wf",
        "trigger": {"provider": "stripe", "event_type": "x"},
        "steps": [{"id": "a", "uses": "slack.post_message", "with": {"text": "1"}}],
        "unknown_field": True,
    }
    with pytest.raises(WorkflowParseError):
        parse_workflow_dict(data)


@pytest.mark.unit
def test_content_hash_stable() -> None:
    assert content_hash(_VALID_YAML) == content_hash(_VALID_YAML)
    assert content_hash(_VALID_YAML) != content_hash(_VALID_YAML + "\n# comment")
