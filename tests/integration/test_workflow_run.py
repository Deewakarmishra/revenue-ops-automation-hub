"""Integration test for end-to-end workflow execution (needs Postgres)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

# Importing connectors registers their actions.
import revops_hub.connectors  # noqa: F401
from revops_hub.engine.executor import run_workflow_for_event
from revops_hub.models.event import Event, EventStatus
from revops_hub.models.run import RunStatus
from revops_hub.models.tenant import Tenant
from revops_hub.workflows.loader import load_workflows_from_dir, upsert_workflow_version
from revops_hub.workflows.parser import parse_workflow_yaml

pytestmark = pytest.mark.integration


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def test_end_to_end_demo_run(pg_engine) -> None:
    with Session(pg_engine, future=True) as session:
        tenant = Tenant(slug="acme", name="Acme")
        session.add(tenant)
        session.flush()

        # Load workflows from the repo's workflows/ directory.
        results = load_workflows_from_dir(
            session, tenant_id=tenant.id, directory=str(_project_root() / "workflows")
        )
        assert results, "expected at least one workflow loaded"

        fixture = json.loads((_project_root() / "data/sample/stripe_checkout_completed.json").read_text())
        event = Event(
            tenant_id=tenant.id,
            provider="stripe",
            event_type=fixture["type"],
            idempotency_key=fixture["id"],
            raw_payload=fixture,
            status=EventStatus.QUEUED,
        )
        session.add(event)
        session.flush()

        run = run_workflow_for_event(session, event.id)

        # Assert while the instance is still session-bound: after commit its
        # attributes expire and the object detaches, so status / step_runs
        # must be read here (the relationship is lazy-loaded).
        assert run is not None
        assert run.status == RunStatus.SUCCEEDED, run.error_message
        assert run.workflow_name == "payment_success_revenue_ops"
        assert len(run.step_runs) == 3
        session.commit()


def test_workflow_version_is_immutable_on_unchanged_content(pg_engine) -> None:
    yaml = """
name: t
trigger:
  provider: stripe
  event_type: x
steps:
  - id: a
    uses: slack.post_message
    with:
      text: hi
"""
    schema = parse_workflow_yaml(yaml)
    with Session(pg_engine, future=True) as session:
        tenant = Tenant(slug="t", name="T")
        session.add(tenant)
        session.flush()
        first = upsert_workflow_version(session, tenant_id=tenant.id, schema=schema, yaml_source=yaml)
        second = upsert_workflow_version(session, tenant_id=tenant.id, schema=schema, yaml_source=yaml)
        third = upsert_workflow_version(
            session, tenant_id=tenant.id, schema=schema, yaml_source=yaml + "\n# changed"
        )
        session.commit()

    assert first.version_number == 1 and first.created_new_version
    assert second.version_number == 1 and not second.created_new_version
    assert third.version_number == 2 and third.created_new_version
