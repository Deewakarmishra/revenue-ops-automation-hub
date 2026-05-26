# Troubleshooting

## `revops db-init` fails with `connection refused`

The Postgres container probably isn't up yet, or the host/port in `.env`
doesn't match what's bound on your machine.

```
docker compose up -d postgres
docker compose logs postgres | tail
psql -h localhost -U revops -d revops_hub -c "select 1"
```

## `Invalid Fernet token` on startup

You changed `FERNET_KEY` after seeding encrypted credentials. Either
revert the key, or re-create the affected `connector_accounts` rows with
their plaintext credentials and call `set_credentials({...})` again under
the new key.

For demos, leaving `FERNET_KEY=__PLACEHOLDER__` is fine — a deterministic
fallback key is derived from `SESSION_SECRET`. Don't do this in production.

## Stripe webhook returns 400 `Invalid signature`

Three usual causes:

1. You're sending the body re-serialized rather than the bytes Stripe
   actually sent. The gateway reads `request.body()` exactly once; if
   you're proxying through another service that re-JSON-encodes the
   payload, the HMAC won't match. Use the raw bytes.
2. The `STRIPE_WEBHOOK_SECRET` in your `.env` doesn't match the secret
   shown in the Stripe dashboard for this endpoint (or the secret printed
   by `stripe listen`).
3. The signed timestamp is older than `STRIPE_SIGNATURE_TOLERANCE_SECONDS`
   (default 300s). Replaying an old event without re-signing will fail.

To skip signature verification entirely during local development, leave
`STRIPE_WEBHOOK_SECRET=__PLACEHOLDER__`.

## Stripe webhook returns 404 `Unknown tenant`

The URL is `/v1/webhooks/{tenant_slug}/stripe`. Make sure `{tenant_slug}`
matches a row in `tenants`. `revops db-init` seeds the demo tenant
`acme` by default.

## Worker doesn't pick up events

```
docker compose logs redis | tail
redis-cli LLEN revops:default
```

If Redis is healthy and the queue has items, make sure the worker is
running and listening to the right queue:

```
revops worker --queues revops:default
```

If the queue is empty but events keep showing `status=queued` in the
console, the gateway's enqueue call failed — check the structured logs
for `enqueue_failed`. The event will sit in `queued` until you either
restart Redis, re-enqueue via the API, or run the workflow manually with
`revops demo-fire`.

## "No workflow registered for this trigger"

The `trigger.provider` and `trigger.event_type` in your YAML must match
the event exactly. Confirm with:

```
psql -h localhost -U revops -d revops_hub -c \
  "select provider, event_type, status from events order by created_at desc limit 5"
```

…and re-check the YAML's `trigger:` section.

## Tests fail because no Postgres

By design — integration tests require a real Postgres because the schema
uses JSONB and PostgreSQL ENUMs. Provide a URL:

```
export REVOPS_TEST_POSTGRES_URL=postgresql+psycopg2://revops:revops@localhost:5432/revops_hub_test
psql -h localhost -U revops -c "create database revops_hub_test"
make test
```

Unit tests don't require any external services and run by default.
