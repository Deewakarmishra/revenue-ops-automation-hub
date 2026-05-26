# Architecture

## Components

- **FastAPI gateway** — receives webhooks, verifies signatures, persists
  events, ACKs fast, and enqueues processing.
- **PostgreSQL** — durable store for tenants, users, connector accounts,
  workflow definitions/versions, events, runs, step runs, DLQ, audit logs.
- **Redis + RQ** — task queue. The gateway enqueues `process_event_job`
  per event; workers pick up jobs and run the matching workflow.
- **Workflow engine** — loads the current workflow version for the event,
  renders each step's parameters via Jinja2, invokes the connector action,
  records a `step_runs` row per attempt, retries with backoff on retryable
  errors, routes terminal failures to the DLQ table.
- **Operator console** — Jinja2 + HTMX views over the same Postgres data
  plus an in-memory mock-call store for the live demo experience.

## Request lifecycle

1. POST `/v1/webhooks/{tenant_slug}/stripe`.
2. Gateway reads the raw body **once** and verifies the
   `Stripe-Signature` HMAC against `STRIPE_WEBHOOK_SECRET` (or skips
   verification when the secret is still the placeholder, for demo use).
3. Gateway calls `ingest_event(...)` which INSERTs the event. A duplicate
   delivery (same `tenant_id` + `provider` + `idempotency_key`) raises an
   IntegrityError that's caught and returned as a 200 `duplicate=true`.
4. Gateway enqueues `process_event_job(event_id)` and returns 200.
5. The worker pops the job, opens a transaction, calls
   `run_workflow_for_event(session, event_id)`.
6. Executor resolves the current `workflow_version` for the event's
   `(provider, event_type)`, creates a `workflow_runs` row, then loops
   over steps. Each step:
   - Skip if `when:` evaluates false.
   - Render `with:` through Jinja2 against `{event, event_meta, steps}`.
   - Invoke the registered `<provider>.<action>` handler.
   - Persist a `step_runs` row with status, duration, rendered input, and
     output (or error).
   - On `ConnectorError(retryable=True)`, sleep `backoff_base ** attempt`
     (capped at `backoff_max`), retry up to `max_attempts`.
7. On terminal failure, the executor inserts a `dead_letter_events` row
   and marks the event `dead_lettered`. On success, the event flips to
   `processed` and the run to `succeeded`.

## Retries

Retry is owned by the **workflow engine**, not RQ. RQ's job-level retry
would re-run the entire workflow on failure, re-executing already-successful
steps. The engine instead retries each step independently with exponential
backoff, capped by `RetryPolicy.backoff_max_seconds`. Steps mark errors as
`retryable=False` when input is obviously malformed (400-class API
responses, missing required parameters) so the engine doesn't waste
retries on broken inputs.

## Idempotency

The unique constraint `uq_events_tenant_provider_idem` is the source of
truth. We rely on Postgres to atomically reject duplicate inserts inside
the same transaction as event persistence — there is no window where the
event is "half written" and a duplicate slips through. Tests
`test_stripe_webhook_persists_event_and_is_idempotent` exercise the dup
behavior end-to-end.

## Multi-tenancy

Every domain table carries a `tenant_id` FK with `ON DELETE CASCADE`.
Console queries always filter by `tenant_id`. Connector credentials are
scoped to `(tenant_id, provider, name)` and stored encrypted in
`connector_accounts.encrypted_payload`.

## Observability

structlog is configured to emit JSON by default with merged contextvars.
The HTTP middleware binds `request_id`, `path`, `method` for the duration
of the request; the executor binds `run_id`, `event_id`, `workflow` while
a workflow run is in flight; connector handlers bind `step`, `attempt`.

## Future extensions

- Replace the in-memory `MockCallStore` with a per-tenant table when you
  want mock-call history to survive process restarts.
- Run `process_event_job` under an alternative worker (Celery, Arq,
  Dramatiq) by swapping `queue/jobs.py`'s enqueue helper.
- Add OpenTelemetry tracing — there is exactly one place (`executor._execute_step`)
  to wrap with a span per step.
