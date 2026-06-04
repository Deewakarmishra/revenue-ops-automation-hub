"""HTML operator console (Jinja2 + HTMX)."""

from __future__ import annotations

import datetime as _dt
import json
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import APIRouter, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import desc, func, select

from revops_hub.api.dependencies import DBSession, get_current_tenant, get_current_user
from revops_hub.api.templating import templates
from revops_hub.config import get_settings
from revops_hub.connectors import list_actions
from revops_hub.connectors.mock_store import get_mock_store
from revops_hub.engine.executor import run_workflow_for_event
from revops_hub.models.connector_account import ConnectorAccount
from revops_hub.models.dlq import DeadLetterEvent
from revops_hub.models.event import Event, EventStatus
from revops_hub.models.run import RunStatus, StepRun, WorkflowRun
from revops_hub.models.workflow import WorkflowDefinition, WorkflowVersion

if TYPE_CHECKING:
    from revops_hub.models.user import User

router = APIRouter(tags=["console"])


def _require_html_user(request: Request, session) -> User:
    user = get_current_user(request, session)
    if user is None:
        raise HTTPException(status_code=status.HTTP_307_TEMPORARY_REDIRECT, headers={"Location": "/login"})
    return user


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request, session: DBSession):
    user = get_current_user(request, session)
    if user is None:
        return RedirectResponse(url="/login")
    tenant = get_current_tenant(user, session)  # type: ignore[arg-type]

    total_events = session.scalar(
        select(func.count()).select_from(Event).where(Event.tenant_id == tenant.id)
    ) or 0
    succeeded = session.scalar(
        select(func.count()).select_from(WorkflowRun).where(
            WorkflowRun.tenant_id == tenant.id, WorkflowRun.status == RunStatus.SUCCEEDED
        )
    ) or 0
    failed = session.scalar(
        select(func.count()).select_from(WorkflowRun).where(
            WorkflowRun.tenant_id == tenant.id, WorkflowRun.status == RunStatus.FAILED
        )
    ) or 0
    dlq_count = session.scalar(
        select(func.count()).select_from(DeadLetterEvent).where(
            DeadLetterEvent.tenant_id == tenant.id, DeadLetterEvent.resolved_at.is_(None)
        )
    ) or 0
    avg_duration_ms = session.scalar(
        select(func.avg(WorkflowRun.duration_ms)).where(
            WorkflowRun.tenant_id == tenant.id, WorkflowRun.status == RunStatus.SUCCEEDED
        )
    )

    recent_runs = list(
        session.scalars(
            select(WorkflowRun)
            .where(WorkflowRun.tenant_id == tenant.id)
            .order_by(desc(WorkflowRun.created_at))
            .limit(10)
        )
    )

    return templates.TemplateResponse(
        "console/dashboard.html",
        {
            "request": request,
            "user": user,
            "tenant": tenant,
            "stats": {
                "events": total_events,
                "succeeded": succeeded,
                "failed": failed,
                "dlq": dlq_count,
                "avg_duration_ms": int(avg_duration_ms or 0),
            },
            "recent_runs": recent_runs,
        },
    )


@router.get("/workflows", response_class=HTMLResponse)
def workflows_list(request: Request, session: DBSession):
    user = get_current_user(request, session)
    if user is None:
        return RedirectResponse(url="/login")
    tenant = get_current_tenant(user, session)  # type: ignore[arg-type]

    rows = list(
        session.scalars(
            select(WorkflowDefinition)
            .where(WorkflowDefinition.tenant_id == tenant.id)
            .order_by(WorkflowDefinition.name)
        )
    )
    return templates.TemplateResponse(
        "console/workflows.html",
        {"request": request, "user": user, "tenant": tenant, "workflows": rows},
    )


@router.get("/workflows/{workflow_id}", response_class=HTMLResponse)
def workflow_detail(workflow_id: uuid.UUID, request: Request, session: DBSession):
    user = get_current_user(request, session)
    if user is None:
        return RedirectResponse(url="/login")
    tenant = get_current_tenant(user, session)  # type: ignore[arg-type]

    wf = session.get(WorkflowDefinition, workflow_id)
    if wf is None or wf.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Workflow not found")
    versions = list(
        session.scalars(
            select(WorkflowVersion)
            .where(WorkflowVersion.definition_id == wf.id)
            .order_by(WorkflowVersion.version_number.desc())
        )
    )
    return templates.TemplateResponse(
        "console/workflow_detail.html",
        {"request": request, "user": user, "tenant": tenant, "workflow": wf, "versions": versions},
    )


@router.get("/events", response_class=HTMLResponse)
def events_list(request: Request, session: DBSession):
    user = get_current_user(request, session)
    if user is None:
        return RedirectResponse(url="/login")
    tenant = get_current_tenant(user, session)  # type: ignore[arg-type]

    rows = list(
        session.scalars(
            select(Event)
            .where(Event.tenant_id == tenant.id)
            .order_by(desc(Event.created_at))
            .limit(100)
        )
    )
    return templates.TemplateResponse(
        "console/events.html",
        {"request": request, "user": user, "tenant": tenant, "events": rows},
    )


@router.get("/runs/{run_id}", response_class=HTMLResponse)
def run_detail(run_id: uuid.UUID, request: Request, session: DBSession):
    user = get_current_user(request, session)
    if user is None:
        return RedirectResponse(url="/login")
    tenant = get_current_tenant(user, session)  # type: ignore[arg-type]

    run = session.get(WorkflowRun, run_id)
    if run is None or run.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Run not found")
    steps = list(
        session.scalars(
            select(StepRun).where(StepRun.workflow_run_id == run.id).order_by(StepRun.step_index)
        )
    )
    event = session.get(Event, run.event_id)
    return templates.TemplateResponse(
        "console/run_detail.html",
        {
            "request": request,
            "user": user,
            "tenant": tenant,
            "run": run,
            "steps": steps,
            "event": event,
        },
    )


@router.get("/dlq", response_class=HTMLResponse)
def dlq_list(request: Request, session: DBSession):
    user = get_current_user(request, session)
    if user is None:
        return RedirectResponse(url="/login")
    tenant = get_current_tenant(user, session)  # type: ignore[arg-type]

    rows = list(
        session.scalars(
            select(DeadLetterEvent)
            .where(DeadLetterEvent.tenant_id == tenant.id, DeadLetterEvent.resolved_at.is_(None))
            .order_by(desc(DeadLetterEvent.created_at))
            .limit(100)
        )
    )
    return templates.TemplateResponse(
        "console/dlq.html",
        {"request": request, "user": user, "tenant": tenant, "items": rows},
    )


@router.get("/mock-calls", response_class=HTMLResponse)
def mock_calls(request: Request, session: DBSession):
    user = get_current_user(request, session)
    if user is None:
        return RedirectResponse(url="/login")
    tenant = get_current_tenant(user, session)  # type: ignore[arg-type]
    return templates.TemplateResponse(
        "console/mock_calls.html",
        {
            "request": request,
            "user": user,
            "tenant": tenant,
            "calls": get_mock_store().recent(limit=100),
        },
    )


@router.get("/runs", response_class=HTMLResponse)
def runs_list(request: Request, session: DBSession):
    user = get_current_user(request, session)
    if user is None:
        return RedirectResponse(url="/login")
    tenant = get_current_tenant(user, session)  # type: ignore[arg-type]

    rows = list(
        session.scalars(
            select(WorkflowRun)
            .where(WorkflowRun.tenant_id == tenant.id)
            .order_by(desc(WorkflowRun.created_at))
            .limit(100)
        )
    )
    return templates.TemplateResponse(
        "console/runs.html",
        {"request": request, "user": user, "tenant": tenant, "runs": rows},
    )


@router.get("/connectors", response_class=HTMLResponse)
def connectors_page(request: Request, session: DBSession):
    user = get_current_user(request, session)
    if user is None:
        return RedirectResponse(url="/login")
    tenant = get_current_tenant(user, session)  # type: ignore[arg-type]

    accounts = list(
        session.scalars(
            select(ConnectorAccount)
            .where(ConnectorAccount.tenant_id == tenant.id)
            .order_by(ConnectorAccount.provider, ConnectorAccount.name)
        )
    )
    accounts_view = [
        {
            "id": a.id,
            "provider": a.provider,
            "name": a.name,
            "is_enabled": a.is_enabled,
            "masked": a.masked_credentials(),
            "public_metadata": a.public_metadata,
            "created_at": a.created_at,
        }
        for a in accounts
    ]
    return templates.TemplateResponse(
        "console/connectors.html",
        {
            "request": request,
            "user": user,
            "tenant": tenant,
            "accounts": accounts_view,
            "actions": list_actions(),
            "connector_mode": get_settings().connector_mode,
        },
    )


def _list_fixtures() -> list[dict]:
    """Return JSON fixtures shipped with the repo for the demo launcher."""

    settings = get_settings()
    # Fixtures live next to the repo root — try CWD first, then the workflows_dir parent.
    candidates = [Path("data/sample"), Path(settings.workflow_dir).parent / "data/sample"]
    for c in candidates:
        if c.exists():
            return [
                {"path": str(p), "name": p.name}
                for p in sorted(c.glob("*.json"))
            ]
    return []


@router.get("/demo", response_class=HTMLResponse)
def demo_page(request: Request, session: DBSession):
    user = get_current_user(request, session)
    if user is None:
        return RedirectResponse(url="/login")
    tenant = get_current_tenant(user, session)  # type: ignore[arg-type]
    return templates.TemplateResponse(
        "console/demo.html",
        {
            "request": request,
            "user": user,
            "tenant": tenant,
            "fixtures": _list_fixtures(),
        },
    )


@router.post("/demo/fire", response_model=None)
def demo_fire(
    request: Request,
    session: DBSession,
    fixture_path: str = Form(...),
    provider: str = Form("stripe"),
):
    user = get_current_user(request, session)
    if user is None:
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    tenant = get_current_tenant(user, session)  # type: ignore[arg-type]

    path = Path(fixture_path)
    if not path.exists() or not path.is_file() or path.suffix != ".json":
        raise HTTPException(status_code=400, detail="Invalid fixture path")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Fixture must be a JSON object")

    event_type = str(payload.get("type") or payload.get("event_type") or "unknown")
    idem = str(payload.get("id") or uuid.uuid4())

    event = Event(
        tenant_id=tenant.id,
        provider=provider,
        event_type=event_type,
        idempotency_key=f"{idem}-{uuid.uuid4().hex[:8]}",  # avoid duplicate-replay collisions in UI
        raw_payload=payload,
        status=EventStatus.QUEUED,
    )
    session.add(event)
    session.flush()
    run = run_workflow_for_event(session, event.id)
    session.commit()

    if run is None:
        return RedirectResponse(url="/events", status_code=status.HTTP_303_SEE_OTHER)
    return RedirectResponse(url=f"/runs/{run.id}", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/dlq/{dlq_id}/replay", response_model=None)
def dlq_replay(dlq_id: uuid.UUID, request: Request, session: DBSession):
    user = get_current_user(request, session)
    if user is None:
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    tenant = get_current_tenant(user, session)  # type: ignore[arg-type]

    dlq = session.get(DeadLetterEvent, dlq_id)
    if dlq is None or dlq.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="DLQ entry not found")
    if dlq.event_id is None:
        raise HTTPException(status_code=400, detail="DLQ entry has no source event to replay")

    event = session.get(Event, dlq.event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Source event no longer exists")
    event.status = EventStatus.QUEUED
    event.error_message = None
    session.flush()

    run = run_workflow_for_event(session, event.id)
    dlq.resolved_at = _dt.datetime.now(_dt.UTC)
    dlq.resolution_note = (dlq.resolution_note or "") + f"\nReplayed by {user.email} at {dlq.resolved_at.isoformat()}"
    session.commit()

    if run is None:
        return RedirectResponse(url="/dlq", status_code=status.HTTP_303_SEE_OTHER)
    return RedirectResponse(url=f"/runs/{run.id}", status_code=status.HTTP_303_SEE_OTHER)
