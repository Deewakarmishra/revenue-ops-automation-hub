# revenue-ops-automation-hub

[![CI](https://github.com/Deewakarmishra/revenue-ops-automation-hub/actions/workflows/ci.yml/badge.svg)](https://github.com/Deewakarmishra/revenue-ops-automation-hub/actions/workflows/ci.yml)

A self-hosted Python platform that turns payment and customer events into
reliable multi-system automations — with signature verification, idempotent
ingestion, queue-backed execution, per-step retries, dead-letter queue,
versioned workflow definitions, encrypted credentials, and an operator
console.

This is the first project in the **Connections & Integrations** portfolio
category. It is intentionally not "another ETL repo": the focus is on
operational automation across SaaS systems (Stripe → CRM → Slack → email),
the way real revenue-ops teams actually run.

## Problem domain

When a payment, refund, failed charge, or high-value lead occurs, multiple
systems need to react in lock-step: the CRM customer record needs to flip
lifecycle stages, finance needs a Slack ping, ops needs an audit log, the
customer needs an email. The cost of these systems falling out of sync is
real (refunded customers still being billed, leads that never get routed,
finance dashboards that don't match Stripe). Off-the-shelf automation tools
solve a slice of this but rarely give you the visibility and reliability
production revenue ops actually requires.

This repo is a reference implementation of the production-grade patterns:

- **Webhook-first ingestion** with raw-body HMAC verification (Stripe) and
  a generic JSON ingestion endpoint for any other source.
- **Idempotent persistence** — the DB unique constraint on
  `(tenant_id, provider, idempotency_key)` collapses duplicate deliveries
  into a single row in the same transaction as the business work.
- **Queue-backed execution** — Redis + RQ workers process events
  asynchronously so the HTTP path returns 200 fast.
- **Workflow engine** — YAML workflow definitions with Jinja2 templated
  parameters, per-step retry policies, exponential backoff, and
  `continue_on_error` semantics.
- **Dead-letter queue** for terminal failures, with a console view for
  operator triage.
- **Versioned workflow definitions** — every change creates a new
  immutable `workflow_versions` row tagged with a SHA-256 content hash.
- **Encrypted connector credentials** (Fernet) — UI/logs only ever see
  masked values.
- **Operator console** (FastAPI + Jinja2 + HTMX) with dashboard, workflows,
  events, run timelines, DLQ, and a mock-call inspector.
- **Demo mode**: every connector defaults to a mock implementation, so the
  whole thing runs end-to-end without any real SaaS credentials.

## Architecture

```mermaid
flowchart LR
  A[External webhook<br/>Stripe / CRM / form] --> B[FastAPI webhook gateway]
  B --> C[Signature + schema validation]
  C --> D[(PostgreSQL<br/>event log)]
  D --> E[Redis queue]
  E --> F[Python worker]
  F --> G[Workflow engine]
  G --> H[Connector actions<br/>CRM · Slack · Email · HTTP]
  G --> I[(Run history<br/>+ step outputs)]
  I --> J[Operator console]
  F --> K[Retry / DLQ]
  K --> J
```

## Layout

```
src/revops_hub/
  config/         pydantic-settings + structlog setup
  db/             SQLAlchemy 2.0 base, engine, session_scope
  models/         tenants, users, connector_accounts, workflow_definitions,
                  workflow_versions, events, workflow_runs, step_runs,
                  dead_letter_events, audit_logs
  security/       Fernet credential cipher, bcrypt passwords
  workflows/      YAML schema, parser, loader (immutable versioning)
  connectors/     base ABC + registry + bundled actions:
                  slack.post_message, hubspot.upsert_contact,
                  email.send, http.request, stripe_signature verifier
  engine/         templating, retry policy, executor (with DLQ routing)
  queue/          Redis + RQ client, run_workflow job
  api/            FastAPI app, webhook + console + auth routers,
                  Jinja2 templates, static CSS
  cli/            Typer CLI: serve, worker, db-init, demo, demo-fire

workflows/        Demo YAML workflows (Stripe + lead + refund)
data/sample/      Sample event fixtures for the demo
alembic/          Migration environment + baseline schema
tests/
  unit/           Parser, retry, templating, connectors, signature, encryption
  integration/    Ingestion + end-to-end run (requires Postgres)
docs/             Architecture, workflow authoring, adding connectors, troubleshooting
```

## Stack

- Python 3.11+
- FastAPI · Uvicorn · Jinja2 · HTMX
- SQLAlchemy 2.0 · Alembic · PostgreSQL 16
- Redis 7 · RQ
- pydantic 2 · pydantic-settings · structlog
- cryptography (Fernet) · passlib (bcrypt)
- httpx · tenacity · PyYAML
- Typer · Rich
- pytest · ruff · black · mypy

## Quickstart

### 1) Run the dependencies

```
docker compose up -d postgres redis
```

### 2) Set up the environment

```
cp .env.example .env
make install
```

The defaults in `.env.example` keep `CONNECTOR_MODE=mock` and every API
key as `__PLACEHOLDER__`, so the platform runs end-to-end without real
SaaS credentials.

### 3) Seed demo data + fire the flagship Stripe event

```
make demo
```

This will:

1. Create the `tenants`, `users`, `workflow_definitions`, etc. tables.
2. Seed an `acme` tenant + `admin@acme.test` user (default password
   printed to the terminal).
3. Load every YAML file under `workflows/` as a versioned workflow.
4. Persist `data/sample/stripe_checkout_completed.json` as an event.
5. Resolve the matching workflow and execute its three steps
   (HubSpot upsert → Slack notify → email send) against the bundled mock
   connectors.

### 4) Explore the operator console

```
make serve
```

Open `http://localhost:8000` and sign in with the credentials printed by
`make demo`. The dashboard shows recent runs, KPIs, and links into the
workflows, events, DLQ, and a **Mock Calls** view that shows the exact
payloads each step would have sent to Slack/HubSpot/email/HTTP in live mode.

### 5) Run the worker (optional, for async ingestion through HTTP)

```
make worker
```

Then POST any Stripe-shaped event to:

```
POST http://localhost:8000/v1/webhooks/acme/stripe
Content-Type: application/json
Stripe-Signature: t=...,v1=...   # required only when STRIPE_WEBHOOK_SECRET is set
```

Or use the generic ingestion endpoint for non-Stripe sources:

```
POST http://localhost:8000/v1/webhooks/acme/forms
X-Event-Type: lead.high_value
X-Idempotency-Key: lead_abc123
```

## CLI

```
revops --help
revops db-init                 # create tables + seed demo data + load workflows
revops demo                    # db-init + fire stripe_checkout_completed
revops demo-fire data/sample/stripe_payment_failed.json --provider stripe
revops list-actions            # list every registered connector action
revops serve                   # run the FastAPI app
revops worker                  # run an RQ worker against settings.rq_queue_default
```

## Switching to live connectors

1. Set `CONNECTOR_MODE=live` in `.env`.
2. Replace the `__PLACEHOLDER__` entries with real values:
   - `STRIPE_WEBHOOK_SECRET` (whsec_... from the Stripe dashboard)
   - `SLACK_WEBHOOK_URL` (https://hooks.slack.com/services/...)
   - `HUBSPOT_PRIVATE_APP_TOKEN` (pat-...)
   - `EMAIL_PROVIDER` (`sendgrid` | `resend`) + `EMAIL_API_KEY`
3. Generate a real `FERNET_KEY`:
   ```
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

Each connector preserves its mock fallback whenever its own credential is
still a placeholder, so a partial rollout (e.g. live Slack, mock HubSpot)
is supported without code changes.

## Workflow definitions

Workflows are plain YAML files dropped under `workflows/`. Example
(`workflows/payment_success_revenue_ops.yaml`):

```yaml
name: payment_success_revenue_ops
trigger:
  provider: stripe
  event_type: checkout.session.completed
retry:
  max_attempts: 4
  backoff_base_seconds: 2.0
  backoff_max_seconds: 30.0
steps:
  - id: upsert_customer
    uses: hubspot.upsert_contact
    with:
      email: "{{ event.data.object.customer_details.email }}"
      lifecycle_stage: customer
  - id: notify_revenue
    uses: slack.post_message
    with:
      channel: "#revenue"
      text: ":moneybag: Payment from {{ event.data.object.customer_details.email }}"
  - id: send_confirmation
    uses: email.send
    with:
      to: "{{ event.data.object.customer_details.email }}"
      subject: "Thanks for your payment"
      template: payment_confirmation
```

Each step renders its `with:` block through Jinja2 against
`{ event, event_meta, steps }`. Steps may use `when:` for conditional
execution, `continue_on_error:` to ignore failures, and per-step `retry:`
to override the workflow default. See `docs/workflow_authoring.md`.

Drop additional YAML files in `workflows/` and re-run `revops db-init` to
register them — the loader creates an immutable `workflow_versions` row
keyed by SHA-256 content hash, so unchanged files are a no-op.

## Tests

```
make test                                     # unit tests
REVOPS_TEST_POSTGRES_URL=postgresql+psycopg2://revops:revops@localhost:5432/revops_hub_test \
  make test                                   # also run integration tests
```

Unit tests cover the workflow parser, retry policy, Jinja templating, all
mock connectors, the Stripe signature verifier, and the Fernet credential
cipher. Integration tests cover idempotent ingestion through the FastAPI
endpoint and an end-to-end workflow run.

## Design notes

- **Signature + idempotency in one transaction.** The Stripe webhook
  endpoint reads the raw request body exactly once, verifies the HMAC, then
  persists the event inside the same transaction. The DB unique constraint
  on `(tenant_id, provider, idempotency_key)` is the source of truth for
  idempotency; an IntegrityError on the second delivery is caught and
  returned as a 200 `duplicate=true` response so Stripe stops retrying.
- **Sync SQLAlchemy on purpose.** The worker pool is RQ (sync). Mixing a
  sync ORM with FastAPI keeps the model code shared between the request
  path and the worker without an async/sync boundary; FastAPI runs sync
  handlers on its threadpool which is fine at the load this platform
  targets.
- **Retries inside the engine, not inside RQ.** RQ's built-in retry is not
  aware of step-level success — we'd re-run successful steps on retry.
  Instead the engine treats each step as a retry boundary, with backoff
  driven by the workflow's RetryPolicy.
- **DLQ is a table, not a Redis queue.** Operators need to be able to
  inspect, annotate, and resolve failures over days, not seconds — Postgres
  is a better store for that than Redis.

## About this code

Open-source companion to the integrations and operator-tooling work done by
[deewakar](https://github.com/Deewakarmishra). For paid implementation, hardening,
or extension of these patterns into a production environment, open an issue.
