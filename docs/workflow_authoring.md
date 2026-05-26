# Workflow authoring

Workflows are plain YAML files under `workflows/`. Each file describes
one workflow: a trigger plus an ordered list of steps. Re-run
`revops db-init` to load new or changed files; identical content is a
no-op (we hash the YAML and skip when the digest matches the latest
version).

## Top-level fields

```yaml
name: snake_case_name        # required, unique within a tenant
description: "..."           # optional, free text shown in the console
enabled: true                # optional, default true
trigger:                     # required
  provider: stripe           # which provider produced the event
  event_type: checkout.session.completed  # provider-specific event type
retry:                       # optional, default below
  max_attempts: 3
  backoff_base_seconds: 2.0
  backoff_max_seconds: 60.0
steps:                       # required, at least one
  - id: my_step              # snake_case, unique within the workflow
    uses: slack.post_message # registered action key
    with: { ... }            # parameters (Jinja-templated)
    when: "event.foo > 0"    # optional, Jinja expression that must be truthy
    continue_on_error: false # optional, default false
    retry: { ... }           # optional, overrides workflow-level retry
```

Unknown fields are rejected by the parser so typos surface early.

## Templating

Every string value inside `with:` is rendered through a sandboxed Jinja2
environment. The context is:

```python
{
  "event": <raw payload>,
  "event_meta": {
    "id": "...uuid...",
    "provider": "stripe",
    "event_type": "checkout.session.completed",
    "idempotency_key": "...",
    "received_at": "2026-01-01T12:00:00+00:00",
  },
  "steps": {
    "<previous_step_id>": <that step's output.data>,
    ...
  },
}
```

`StrictUndefined` is enabled — referencing a missing key fails the step
rather than silently rendering an empty string.

`when:` expressions are evaluated as Jinja2 expressions and coerced to
bool; for example `event.amount > 100` or
`steps.upsert_customer.email is not none`.

## Conditional execution

```yaml
- id: send_followup
  uses: email.send
  when: "event.lead_score >= 80"
  with:
    to: "{{ event.email }}"
    subject: "Welcome"
```

## Per-step retry overrides

```yaml
- id: flaky_external
  uses: http.request
  retry:
    max_attempts: 10
    backoff_base_seconds: 1.5
    backoff_max_seconds: 60
  with:
    method: POST
    url: https://example.com/notify
```

## Continuing past failures

```yaml
- id: best_effort_audit
  uses: http.request
  continue_on_error: true
  with:
    method: POST
    url: https://internal.example.com/audit
```

When `continue_on_error: true` and the step fails terminally, the workflow
keeps executing subsequent steps. The step's failure is still visible in
the run timeline and logged.

## Available actions

Inspect at runtime:

```
revops list-actions
```

Bundled actions:

- `slack.post_message` — `text` (required), `channel` (optional).
- `hubspot.upsert_contact` — `email` (required), `lifecycle_stage`,
  `properties` (dict).
- `email.send` — `to` (required), `subject`, `template`, `body`.
- `http.request` — `url` (required), `method` (default POST),
  `json`, `headers`, `params`.

## Registering a new action

See `docs/adding_connectors.md`.
