"""Pydantic schema describing a workflow definition file."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_STEP_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_USES_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}\.[a-z][a-z0-9_]{0,63}$")
_WORKFLOW_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,99}$")


class RetryPolicy(BaseModel):
    """Per-step retry policy. Overrides workflow-level defaults."""

    model_config = ConfigDict(extra="forbid")

    max_attempts: int = Field(default=3, ge=1, le=20)
    backoff_base_seconds: float = Field(default=2.0, gt=0)
    backoff_max_seconds: float = Field(default=60.0, gt=0)


class TriggerDefinition(BaseModel):
    """Describes which inbound event should trigger the workflow."""

    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=64)
    event_type: str = Field(min_length=1, max_length=120)


class StepDefinition(BaseModel):
    """One step within a workflow."""

    model_config = ConfigDict(extra="forbid")

    id: str
    uses: str
    with_: dict[str, Any] = Field(default_factory=dict, alias="with")
    when: str | None = None
    continue_on_error: bool = False
    retry: RetryPolicy | None = None

    @field_validator("id")
    @classmethod
    def _validate_id(cls, v: str) -> str:
        if not _STEP_ID_RE.match(v):
            raise ValueError(
                "Step id must be lowercase letters/digits/underscores, starting with a letter "
                "(1-64 chars)."
            )
        return v

    @field_validator("uses")
    @classmethod
    def _validate_uses(cls, v: str) -> str:
        if not _USES_RE.match(v):
            raise ValueError(
                "Step `uses` must look like `<provider>.<action>` (e.g. slack.post_message)."
            )
        return v


class WorkflowDefinitionSchema(BaseModel):
    """Full workflow definition as parsed from YAML/JSON."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    name: str
    description: str | None = None
    enabled: bool = True
    trigger: TriggerDefinition
    retry: RetryPolicy = Field(default_factory=RetryPolicy)
    steps: list[StepDefinition] = Field(min_length=1)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, v: str) -> str:
        if not _WORKFLOW_NAME_RE.match(v):
            raise ValueError(
                "Workflow name must be snake_case, start with a letter, 1-100 chars."
            )
        return v

    @model_validator(mode="after")
    def _validate_unique_step_ids(self) -> "WorkflowDefinitionSchema":
        seen: set[str] = set()
        for step in self.steps:
            if step.id in seen:
                raise ValueError(f"Duplicate step id: {step.id}")
            seen.add(step.id)
        return self
