"""Load workflow YAML files from disk and persist them as versioned definitions."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from revops_hub.config import get_logger
from revops_hub.models.workflow import WorkflowDefinition, WorkflowVersion
from revops_hub.workflows.parser import content_hash, parse_workflow_yaml
from revops_hub.workflows.schema import WorkflowDefinitionSchema

_log = get_logger(__name__)


@dataclass
class WorkflowLoadResult:
    workflow_name: str
    definition_id: uuid.UUID
    version_id: uuid.UUID
    version_number: int
    created_new_version: bool


def upsert_workflow_version(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    schema: WorkflowDefinitionSchema,
    yaml_source: str,
) -> WorkflowLoadResult:
    """Insert or update a workflow definition and append a new version when content changes."""

    definition = session.scalar(
        select(WorkflowDefinition).where(
            WorkflowDefinition.tenant_id == tenant_id,
            WorkflowDefinition.name == schema.name,
        )
    )
    if definition is None:
        definition = WorkflowDefinition(
            tenant_id=tenant_id,
            name=schema.name,
            description=schema.description,
            is_enabled=schema.enabled,
            trigger_provider=schema.trigger.provider,
            trigger_event_type=schema.trigger.event_type,
        )
        session.add(definition)
        session.flush()

    digest = content_hash(yaml_source)

    # If latest version already matches, no-op.
    latest = session.scalar(
        select(WorkflowVersion)
        .where(WorkflowVersion.definition_id == definition.id)
        .order_by(WorkflowVersion.version_number.desc())
        .limit(1)
    )
    if latest is not None and latest.content_hash == digest:
        return WorkflowLoadResult(
            workflow_name=schema.name,
            definition_id=definition.id,
            version_id=latest.id,
            version_number=latest.version_number,
            created_new_version=False,
        )

    next_version_number = (latest.version_number + 1) if latest else 1

    # Mark previous versions as not current
    if latest is not None:
        session.execute(
            WorkflowVersion.__table__.update()
            .where(WorkflowVersion.definition_id == definition.id)
            .values(is_current=False)
        )

    new_version = WorkflowVersion(
        definition_id=definition.id,
        version_number=next_version_number,
        content_hash=digest,
        yaml_source=yaml_source,
        parsed_definition=schema.model_dump(by_alias=True, mode="json"),
        is_current=True,
    )
    session.add(new_version)
    session.flush()

    # Refresh trigger metadata in case it changed
    definition.description = schema.description
    definition.is_enabled = schema.enabled
    definition.trigger_provider = schema.trigger.provider
    definition.trigger_event_type = schema.trigger.event_type
    session.flush()

    return WorkflowLoadResult(
        workflow_name=schema.name,
        definition_id=definition.id,
        version_id=new_version.id,
        version_number=new_version.version_number,
        created_new_version=True,
    )


def load_workflows_from_dir(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    directory: str | Path,
) -> list[WorkflowLoadResult]:
    """Parse every ``*.yaml`` file in ``directory`` and upsert them as workflows."""

    path = Path(directory)
    if not path.exists():
        _log.warning("workflow_dir_missing", directory=str(path))
        return []

    results: list[WorkflowLoadResult] = []
    for yaml_path in sorted(path.glob("*.yaml")):
        source = yaml_path.read_text(encoding="utf-8")
        schema = parse_workflow_yaml(source)
        result = upsert_workflow_version(
            session, tenant_id=tenant_id, schema=schema, yaml_source=source
        )
        _log.info(
            "workflow_loaded",
            path=str(yaml_path),
            workflow=result.workflow_name,
            version=result.version_number,
            new_version=result.created_new_version,
        )
        results.append(result)
    return results
