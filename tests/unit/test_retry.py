"""Tests for retry decisions."""

from __future__ import annotations

import pytest

from revops_hub.connectors.base import ConnectorError
from revops_hub.engine.retry import decide_retry, next_backoff_seconds
from revops_hub.workflows.schema import RetryPolicy


@pytest.mark.unit
def test_backoff_grows_exponentially_and_caps() -> None:
    p = RetryPolicy(max_attempts=10, backoff_base_seconds=2.0, backoff_max_seconds=10.0)
    assert next_backoff_seconds(1, p) == 2.0
    assert next_backoff_seconds(2, p) == 4.0
    assert next_backoff_seconds(3, p) == 8.0
    # capped
    assert next_backoff_seconds(8, p) == 10.0


@pytest.mark.unit
def test_retry_terminal_error_does_not_retry() -> None:
    p = RetryPolicy(max_attempts=5)
    err = ConnectorError("bad input", retryable=False)
    decision = decide_retry(attempt=1, error=err, policy=p)
    assert decision.should_retry is False
    assert decision.reason == "terminal_error"


@pytest.mark.unit
def test_retry_retryable_error_increments_attempt() -> None:
    p = RetryPolicy(max_attempts=3, backoff_base_seconds=1.5, backoff_max_seconds=10)
    err = ConnectorError("network blip", retryable=True)
    decision = decide_retry(attempt=1, error=err, policy=p)
    assert decision.should_retry is True
    assert decision.next_attempt == 2
    assert decision.backoff_seconds == 1.5


@pytest.mark.unit
def test_retry_max_attempts_exhausted() -> None:
    p = RetryPolicy(max_attempts=2)
    err = ConnectorError("network blip", retryable=True)
    decision = decide_retry(attempt=2, error=err, policy=p)
    assert decision.should_retry is False
    assert decision.reason == "max_attempts_exhausted"


@pytest.mark.unit
def test_retry_generic_exception_treated_retryable_until_exhaustion() -> None:
    p = RetryPolicy(max_attempts=2)
    err = RuntimeError("boom")
    first = decide_retry(attempt=1, error=err, policy=p)
    assert first.should_retry is True
    second = decide_retry(attempt=2, error=err, policy=p)
    assert second.should_retry is False
