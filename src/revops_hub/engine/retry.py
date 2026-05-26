"""Retry policy: classify errors and compute backoff intervals."""

from __future__ import annotations

from dataclasses import dataclass

from revops_hub.connectors.base import ConnectorError
from revops_hub.workflows.schema import RetryPolicy


@dataclass
class RetryDecision:
    should_retry: bool
    next_attempt: int
    backoff_seconds: float
    reason: str


def next_backoff_seconds(attempt: int, policy: RetryPolicy) -> float:
    """Exponential backoff: base ** attempt, capped at max."""

    raw = policy.backoff_base_seconds ** max(attempt, 1)
    return float(min(raw, policy.backoff_max_seconds))


def decide_retry(
    *,
    attempt: int,
    error: BaseException,
    policy: RetryPolicy,
) -> RetryDecision:
    """Decide whether to retry the failed step."""

    retryable_default = True
    if isinstance(error, ConnectorError):
        retryable_default = error.retryable

    if not retryable_default:
        return RetryDecision(
            should_retry=False,
            next_attempt=attempt,
            backoff_seconds=0.0,
            reason="terminal_error",
        )

    if attempt >= policy.max_attempts:
        return RetryDecision(
            should_retry=False,
            next_attempt=attempt,
            backoff_seconds=0.0,
            reason="max_attempts_exhausted",
        )

    return RetryDecision(
        should_retry=True,
        next_attempt=attempt + 1,
        backoff_seconds=next_backoff_seconds(attempt, policy),
        reason="retryable_error",
    )
