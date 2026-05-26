"""Workflow execution engine."""

from __future__ import annotations

import datetime as _dt
import time
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session
from structlog.contextvars import bind_contextvars, unbind_contextvars

from revops_hub.config import get_logger, get_settings
from revops_hub.connectors.base import ActionContext, ActionResult, ConnectorError
from revops_hub.connectors.registry import ActionNotFoundError, get_action
from revops_hub.engine.retry import decide_retry
from revops_hub.engine.templating import RenderError, evaluate_condition, render_params
from revops_hub.models.dlq import DeadLetterEvent
from revops_hub.models.event import Event, EventStatus
from revops_hub.models.run import RunStatus, StepRun, StepStatus, WorkflowRun
from revops_hub.models.workflow import WorkflowDefinition, WorkflowVersion
from revops_hub.workflows.schema import RetryPolicy, StepDefinition, WorkflowDefinitionSchema

_log = get_logger(__name__)


def _now() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def _build_context(event: Event, step_outputs: dict[str, dict]) -> dict:
    return {
        "event": event.raw_payload,
        "event_meta": {
            "id": str(event.id),
            "provider": event.provider,
            "event_type": event.event_type,
            "idempotency_key": event.idempotency_key,
            "received_at": event.created_at.isoformat() if event.created_at else None,
        },
        "steps": step_outputs,
    }


def _find_workflow_version(
    session: Session, *, tenant_id: uuid.UUID, provider: str, event_type: str
) -> WorkflowVersion | None:
    """Return the current version of the first enabled workflow matching the event."""

    definition = session.scalar(
        select(WorkflowDefinition).where(
            WorkflowDefinition.tenant_id == tenant_id,
            WorkflowDefinition.is_enabled.is_(True),
            WorkflowDefinition.trigger_provider == provider,
            WorkflowDefinition.trigger_event_type == event_type,
        )
    )
    if definition is None:
        return None
    return session.scalar(
        select(WorkflowVersion)
        .where(WorkflowVersion.definition_id == definition.id, WorkflowVersion.is_current.is_(True))
        .order_by(WorkflowVersion.version_number.desc())
        .limit(1)
    )


def _execute_step(
    *,
    step: StepDefinition,
    workflow_policy: RetryPolicy,
    context: dict,
    tenant_id: uuid.UUID,
    run_id: uuid.UUID,
) -> tuple[StepStatus, dict, str | None, int]:
    """Execute one step inline with retry. Returns (status, output, error, attempts)."""

    policy = step.retry or workflow_policy
    attempt = 1
    last_error: str | None = None
    last_output: dict = {}

    while True:
        try:
            params = render_params(step.with_, context)
        except RenderError as exc:
            return StepStatus.FAILED, {}, str(exc), attempt

        action_ctx = ActionContext(
            tenant_id=tenant_id,
            run_id=run_id,
            step_id=step.id,
            attempt=attempt,
            logger=_log.bind(step=step.id, attempt=attempt),
        )
        try:
            handler = get_action(step.uses)
            result: ActionResult = handler(params, action_ctx)
            last_output = result.to_dict()
            if result.ok:
                return StepStatus.SUCCEEDED, last_output, None, attempt
            last_error = "Action returned ok=False"
        except ActionNotFoundError:
            return (
                StepStatus.FAILED,
                {},
                f"No handler registered for `{step.uses}`",
                attempt,
            )
        except ConnectorError as exc:
            last_error = str(exc)
            decision = decide_retry(attempt=attempt, error=exc, policy=policy)
            _log.warning(
                "step_error",
                step=step.id,
                attempt=attempt,
                error=last_error,
                retryable=decision.should_retry,
                reason=decision.reason,
            )
            if not decision.should_retry:
                return StepStatus.FAILED, {"error": last_error}, last_error, attempt
            time.sleep(decision.backoff_seconds)
            attempt = decision.next_attempt
            continue
        except Exception as exc:  # noqa: BLE001 — defensive catch-all
            last_error = f"Unexpected error: {exc}"
            decision = decide_retry(attempt=attempt, error=exc, policy=policy)
            _log.error("step_unexpected_error", step=step.id, attempt=attempt, error=last_error)
            if not decision.should_retry:
                return StepStatus.FAILED, {"error": last_error}, last_error, attempt
            time.sleep(decision.backoff_seconds)
            attempt = decision.next_attempt
            continue


def execute_workflow_run(session: Session, run: WorkflowRun) -> WorkflowRun:
    """Execute the steps of an already-created WorkflowRun synchronously.

    The caller is responsible for the surrounding transaction.
    """

    settings = get_settings()
    version = session.get(WorkflowVersion, run.workflow_version_id)
    if version is None:
        run.status = RunStatus.FAILED
        run.error_message = "Workflow version not found"
        return run

    schema = WorkflowDefinitionSchema.model_validate(version.parsed_definition)
    event = session.get(Event, run.event_id)
    if event is None:
        run.status = RunStatus.FAILED
        run.error_message = "Event not found"
        return run

    bind_contextvars(run_id=str(run.id), event_id=str(event.id), workflow=schema.name)
    run.status = RunStatus.RUNNING
    run.started_at = _now()
    step_outputs: dict[str, dict] = {}

    try:
        for index, step in enumerate(schema.steps):
            context = _build_context(event, step_outputs)
            if not evaluate_condition(step.when, context):
                step_run = StepRun(
                    workflow_run_id=run.id,
                    step_index=index,
                    step_id=step.id,
                    uses=step.uses,
                    status=StepStatus.SKIPPED,
                    started_at=_now(),
                    finished_at=_now(),
                    duration_ms=0,
                    rendered_input={},
                    output={"skipped": True, "reason": "when_false"},
                )
                session.add(step_run)
                step_outputs[step.id] = {"status": "skipped"}
                continue

            started = _now()
            status, output, error, attempts = _execute_step(
                step=step,
                workflow_policy=schema.retry,
                context=context,
                tenant_id=run.tenant_id,
                run_id=run.id,
            )
            finished = _now()
            duration_ms = int((finished - started).total_seconds() * 1000)

            step_run = StepRun(
                workflow_run_id=run.id,
                step_index=index,
                step_id=step.id,
                uses=step.uses,
                status=status,
                attempt=attempts,
                started_at=started,
                finished_at=finished,
                duration_ms=duration_ms,
                rendered_input=render_params(step.with_, context) if not error else {},
                output=output,
                error_message=error,
            )
            session.add(step_run)
            session.flush()

            step_outputs[step.id] = output.get("data", output) if isinstance(output, dict) else {}

            if status == StepStatus.FAILED and not step.continue_on_error:
                run.status = RunStatus.FAILED
                run.error_message = error or "Step failed"
                run.finished_at = _now()
                run.duration_ms = int((run.finished_at - run.started_at).total_seconds() * 1000)
                _route_to_dlq(session, run, event, reason=f"step:{step.id}", error_message=error)
                return run

        run.status = RunStatus.SUCCEEDED
        run.finished_at = _now()
        run.duration_ms = int((run.finished_at - run.started_at).total_seconds() * 1000)
        event.status = EventStatus.PROCESSED
        return run
    finally:
        unbind_contextvars("run_id", "event_id", "workflow")


def _route_to_dlq(
    session: Session,
    run: WorkflowRun,
    event: Event,
    *,
    reason: str,
    error_message: str | None,
) -> None:
    """Persist a DLQ entry for a terminally failed run."""

    event.status = EventStatus.DEAD_LETTERED
    session.add(
        DeadLetterEvent(
            tenant_id=run.tenant_id,
            event_id=event.id,
            workflow_run_id=run.id,
            reason=reason,
            error_message=error_message,
            attempts=run.attempt,
            last_attempt_at=_now(),
            payload={"event_type": event.event_type, "workflow": run.workflow_name},
        )
    )


def run_workflow_for_event(session: Session, event_id: uuid.UUID) -> WorkflowRun | None:
    """High-level entrypoint used by the queue worker.

    Looks up the matching workflow, creates a WorkflowRun, executes it,
    and persists everything within ``session``'s transaction.
    """

    event = session.get(Event, event_id)
    if event is None:
        _log.warning("event_not_found", event_id=str(event_id))
        return None

    if event.status in {EventStatus.PROCESSED, EventStatus.DEAD_LETTERED}:
        _log.info("event_already_terminal", event_id=str(event_id), status=event.status)
        return None

    version = _find_workflow_version(
        session,
        tenant_id=event.tenant_id,
        provider=event.provider,
        event_type=event.event_type,
    )
    if version is None:
        event.status = EventStatus.FAILED
        event.error_message = "No workflow registered for this trigger"
        _log.info(
            "no_workflow_for_event",
            provider=event.provider,
            event_type=event.event_type,
        )
        return None

    run = WorkflowRun(
        tenant_id=event.tenant_id,
        event_id=event.id,
        workflow_version_id=version.id,
        workflow_name=version.definition.name,
        status=RunStatus.PENDING,
        attempt=1,
    )
    session.add(run)
    session.flush()

    event.status = EventStatus.PROCESSING
    session.flush()

    execute_workflow_run(session, run)
    return run
