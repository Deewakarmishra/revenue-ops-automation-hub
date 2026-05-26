"""Tests for the workflow definition schema."""

from __future__ import annotations

import pytest

from revops_hub.workflows.schema import RetryPolicy, WorkflowDefinitionSchema


@pytest.mark.unit
def test_retry_policy_defaults() -> None:
    p = RetryPolicy()
    assert p.max_attempts == 3
    assert p.backoff_base_seconds == 2.0


@pytest.mark.unit
def test_per_step_retry_overrides_workflow_default() -> None:
    schema = WorkflowDefinitionSchema.model_validate(
        {
            "name": "wf",
            "trigger": {"provider": "stripe", "event_type": "x"},
            "retry": {"max_attempts": 5, "backoff_base_seconds": 1.0, "backoff_max_seconds": 5},
            "steps": [
                {
                    "id": "a",
                    "uses": "slack.post_message",
                    "with": {"text": "1"},
                    "retry": {"max_attempts": 1},
                }
            ],
        }
    )
    assert schema.retry.max_attempts == 5
    assert schema.steps[0].retry is not None
    assert schema.steps[0].retry.max_attempts == 1


@pytest.mark.unit
def test_step_with_when_clause_parses() -> None:
    schema = WorkflowDefinitionSchema.model_validate(
        {
            "name": "wf",
            "trigger": {"provider": "stripe", "event_type": "x"},
            "steps": [
                {
                    "id": "a",
                    "uses": "slack.post_message",
                    "with": {"text": "1"},
                    "when": "event.amount > 100",
                }
            ],
        }
    )
    assert schema.steps[0].when == "event.amount > 100"
