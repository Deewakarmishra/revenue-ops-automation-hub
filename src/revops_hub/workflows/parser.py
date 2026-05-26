"""Parse workflow definitions from YAML strings or already-loaded dicts."""

from __future__ import annotations

import hashlib
from typing import Any

import yaml
from pydantic import ValidationError

from revops_hub.workflows.schema import WorkflowDefinitionSchema


class WorkflowParseError(ValueError):
    """Raised when a workflow definition is invalid."""


def parse_workflow_dict(data: dict[str, Any]) -> WorkflowDefinitionSchema:
    try:
        return WorkflowDefinitionSchema.model_validate(data)
    except ValidationError as exc:
        raise WorkflowParseError(str(exc)) from exc


def parse_workflow_yaml(source: str) -> WorkflowDefinitionSchema:
    try:
        data = yaml.safe_load(source)
    except yaml.YAMLError as exc:
        raise WorkflowParseError(f"Invalid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise WorkflowParseError("Workflow document must be a mapping at the top level.")
    return parse_workflow_dict(data)


def content_hash(yaml_source: str) -> str:
    """Stable SHA-256 hex digest used to dedupe identical workflow versions."""

    return hashlib.sha256(yaml_source.encode("utf-8")).hexdigest()
