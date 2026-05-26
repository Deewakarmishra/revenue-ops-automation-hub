"""RQ job definitions."""

from __future__ import annotations

import uuid

from rq.job import Job

from revops_hub.config import get_logger
from revops_hub.db import session_scope
from revops_hub.engine.executor import run_workflow_for_event
from revops_hub.queue.client import get_queue

_log = get_logger(__name__)


def process_event_job(event_id: str) -> dict:
    """Process a single Event end-to-end. Designed to be enqueued via RQ."""

    eid = uuid.UUID(event_id)
    _log.info("process_event_start", event_id=event_id)
    with session_scope() as session:
        run = run_workflow_for_event(session, eid)
        if run is None:
            return {"event_id": event_id, "status": "skipped"}
        return {
            "event_id": event_id,
            "run_id": str(run.id),
            "status": run.status.value,
            "workflow": run.workflow_name,
            "duration_ms": run.duration_ms,
        }


def enqueue_event_processing(event_id: uuid.UUID | str) -> Job:
    """Enqueue an event for asynchronous processing by the worker pool."""

    queue = get_queue()
    return queue.enqueue(
        process_event_job,
        str(event_id),
        job_timeout=300,
        retry=None,  # we handle retries inside the workflow engine
        description=f"process_event:{event_id}",
    )
