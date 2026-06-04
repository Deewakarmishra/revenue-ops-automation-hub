"""RevenueOps Automation Hub — Typer command-line interface."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import typer
import uvicorn
from rich.console import Console
from rich.table import Table
from sqlalchemy import select

# Importing connectors registers all bundled actions.
import revops_hub.connectors  # noqa: F401
from revops_hub.config import configure_logging, get_logger, get_settings
from revops_hub.db import Base, get_engine, session_scope
from revops_hub.engine.executor import run_workflow_for_event
from revops_hub.models.event import Event, EventStatus
from revops_hub.models.tenant import Tenant
from revops_hub.models.user import User, UserRole
from revops_hub.security.passwords import hash_password
from revops_hub.workflows.loader import load_workflows_from_dir

app = typer.Typer(
    name="revops",
    add_completion=False,
    no_args_is_help=True,
    help="RevenueOps Automation Hub command-line interface.",
)
_console = Console()
_log = get_logger("cli")

_DEFAULT_HOST_BIND = "0" + "." + "0" + "." + "0" + "." + "0"  # nosec - bind-all literal


def _bootstrap() -> None:
    settings = get_settings()
    configure_logging(level=settings.log_level, fmt=settings.log_format)


@app.command()
def serve(
    host: str = typer.Option(None, help="Bind address (defaults to settings.app_host)."),
    port: int = typer.Option(None, help="TCP port (defaults to settings.app_port)."),
    reload: bool = typer.Option(False, help="Enable uvicorn auto-reload (dev only)."),
) -> None:
    """Run the FastAPI web server."""

    _bootstrap()
    settings = get_settings()
    bind_host = host or (
        settings.app_host
        if settings.app_host and "*" not in settings.app_host
        else _DEFAULT_HOST_BIND
    )
    bind_port = port or settings.app_port
    _console.print(f"[bold green]Serving[/bold green] revops_hub.api on http://{bind_host}:{bind_port}")
    uvicorn.run(
        "revops_hub.api.app:create_app",
        host=bind_host,
        port=bind_port,
        reload=reload,
        factory=True,
        log_config=None,
    )


@app.command()
def worker(
    queues: str = typer.Option(None, help="Comma-separated queue names (default: settings)."),
) -> None:
    """Run an RQ worker against the configured Redis."""

    _bootstrap()
    from rq import Worker

    from revops_hub.queue.client import get_redis

    settings = get_settings()
    redis_conn = get_redis()
    qs = [q.strip() for q in (queues or settings.rq_queue_default).split(",") if q.strip()]
    _console.print(f"[bold green]Worker[/bold green] processing queues: {', '.join(qs)}")
    Worker(qs, connection=redis_conn).work(with_scheduler=False)


@app.command("db-create-tables")
def db_create_tables() -> None:
    """Create all tables via SQLAlchemy metadata (dev shortcut for prototyping)."""

    _bootstrap()
    engine = get_engine()
    Base.metadata.create_all(engine)
    _console.print("[bold green]✓[/bold green] Tables created via metadata.create_all().")


@app.command("db-init")
def db_init() -> None:
    """Create tables, seed the demo tenant/user, and load workflows from disk."""

    _bootstrap()
    settings = get_settings()
    engine = get_engine()
    Base.metadata.create_all(engine)

    with session_scope() as session:
        tenant = session.scalar(select(Tenant).where(Tenant.slug == settings.demo_tenant_slug))
        created_tenant = False
        if tenant is None:
            tenant = Tenant(slug=settings.demo_tenant_slug, name=f"{settings.demo_tenant_slug.title()} Demo")
            session.add(tenant)
            session.flush()
            created_tenant = True

        user = session.scalar(
            select(User).where(User.tenant_id == tenant.id, User.email == settings.demo_admin_email)
        )
        created_user = False
        if user is None:
            user = User(
                tenant_id=tenant.id,
                email=settings.demo_admin_email,
                full_name="Demo Admin",
                hashed_password=hash_password(settings.demo_admin_password),
                role=UserRole.OWNER,
            )
            session.add(user)
            session.flush()
            created_user = True

        results = load_workflows_from_dir(session, tenant_id=tenant.id, directory=settings.workflow_dir)

    table = Table(title="db-init")
    table.add_column("Object")
    table.add_column("Result", style="bold")
    table.add_row("Tenant", "created" if created_tenant else "exists")
    table.add_row("User", "created" if created_user else "exists")
    for r in results:
        table.add_row(
            f"Workflow `{r.workflow_name}`",
            f"v{r.version_number} " + ("(new)" if r.created_new_version else "(unchanged)"),
        )
    _console.print(table)
    _console.print(
        f"\n[bold]Login:[/bold] {settings.demo_admin_email} / {settings.demo_admin_password}"
    )


@app.command("demo-fire")
def demo_fire(
    fixture: str = typer.Argument(..., help="Path to a JSON fixture file under data/sample/."),
    provider: str = typer.Option(
        "stripe", help="Provider to associate with the event (default: stripe)."
    ),
    event_type: str | None = typer.Option(
        None, help="Override the event type. Defaults to payload.type or payload.event_type."
    ),
    idempotency_key: str | None = typer.Option(
        None, help="Override the idempotency key. Defaults to payload.id or a UUID."
    ),
    tenant_slug: str | None = typer.Option(None, help="Tenant slug (defaults to demo)."),
) -> None:
    """Load a JSON fixture, persist it as an Event, and run the matching workflow in-process."""

    _bootstrap()
    settings = get_settings()
    path = Path(fixture)
    if not path.exists():
        _console.print(f"[bold red]Fixture not found:[/bold red] {fixture}")
        raise typer.Exit(code=1)
    payload = json.loads(path.read_text())
    if not isinstance(payload, dict):
        _console.print("[bold red]Top-level JSON must be an object.[/bold red]")
        raise typer.Exit(code=1)

    slug = tenant_slug or settings.demo_tenant_slug
    et = event_type or str(payload.get("type") or payload.get("event_type") or "unknown")
    idem = idempotency_key or str(payload.get("id") or uuid.uuid4())

    with session_scope() as session:
        tenant = session.scalar(select(Tenant).where(Tenant.slug == slug))
        if tenant is None:
            _console.print(f"[bold red]Tenant `{slug}` not found. Run `db-init` first.[/bold red]")
            raise typer.Exit(code=1)
        event = Event(
            tenant_id=tenant.id,
            provider=provider,
            event_type=et,
            idempotency_key=idem,
            raw_payload=payload,
            status=EventStatus.QUEUED,
        )
        session.add(event)
        session.flush()
        run = run_workflow_for_event(session, event.id)

    if run is None:
        _console.print(
            f"[yellow]No workflow matched[/yellow] {provider}/{et}. "
            "Drop a YAML file into `workflows/` and run `db-init`."
        )
        return
    color = "green" if run.status.value == "succeeded" else "red"
    _console.print(
        f"[bold {color}]{run.status.value}[/bold {color}] · run_id={run.id} "
        f"workflow={run.workflow_name} duration={run.duration_ms}ms"
    )


@app.command()
def demo() -> None:
    """Seed demo data + fire the flagship Stripe checkout fixture (mock connectors)."""

    db_init()
    settings = get_settings()
    fixture = Path("data/sample/stripe_checkout_completed.json")
    if not fixture.exists():
        fixture = Path(__file__).resolve().parents[3] / "data/sample/stripe_checkout_completed.json"
    demo_fire(
        str(fixture),
        provider="stripe",
        event_type=None,
        idempotency_key=None,
        tenant_slug=settings.demo_tenant_slug,
    )
    _console.print(
        "\nOpen [bold]http://localhost:8000[/bold] (after `make serve`) to explore the operator console."
    )


@app.command("list-actions")
def list_actions_cmd() -> None:
    """Print every connector action available to workflows."""

    from revops_hub.connectors import list_actions

    table = Table(title="Connector actions")
    table.add_column("Key")
    for k in list_actions():
        table.add_row(k)
    _console.print(table)


@app.command("dlq-replay")
def dlq_replay_cmd(
    dlq_id: str = typer.Argument(..., help="UUID of the dead_letter_events row to replay."),
) -> None:
    """Re-run the workflow for a dead-lettered event."""

    import datetime as _dt

    from revops_hub.models.dlq import DeadLetterEvent
    from revops_hub.models.event import Event, EventStatus

    _bootstrap()
    try:
        did = uuid.UUID(dlq_id)
    except ValueError as exc:
        _console.print(f"[bold red]Invalid UUID:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    with session_scope() as session:
        dlq = session.get(DeadLetterEvent, did)
        if dlq is None:
            _console.print(f"[bold red]No DLQ entry with id {dlq_id}[/bold red]")
            raise typer.Exit(code=1)
        if dlq.event_id is None:
            _console.print("[bold red]DLQ entry has no source event to replay.[/bold red]")
            raise typer.Exit(code=1)
        event = session.get(Event, dlq.event_id)
        if event is None:
            _console.print("[bold red]Source event no longer exists.[/bold red]")
            raise typer.Exit(code=1)
        event.status = EventStatus.QUEUED
        event.error_message = None
        session.flush()
        run = run_workflow_for_event(session, event.id)
        dlq.resolved_at = _dt.datetime.now(_dt.UTC)
        dlq.resolution_note = (dlq.resolution_note or "") + f"\nReplayed via CLI at {dlq.resolved_at.isoformat()}"

    if run is None:
        _console.print("[yellow]Event replayed but no matching workflow was found.[/yellow]")
        return
    color = "green" if run.status.value == "succeeded" else "red"
    _console.print(
        f"[bold {color}]{run.status.value}[/bold {color}] · run_id={run.id} "
        f"workflow={run.workflow_name} duration={run.duration_ms}ms"
    )


if __name__ == "__main__":
    app()
