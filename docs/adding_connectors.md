# Adding a connector

A connector contributes one or more **actions** that workflows can call.
An action is a function with the signature:

```python
def my_action(params: dict, ctx: ActionContext) -> ActionResult: ...
```

It is registered with a `<provider>.<action>` key on import.

## Minimum viable connector

Create a new module `src/revops_hub/connectors/my_provider.py`:

```python
"""my_provider connector."""

import datetime as _dt
from typing import Any

import httpx

from revops_hub.connectors.base import ActionContext, ActionResult, ConnectorError
from revops_hub.connectors.mock_store import MockCall
from revops_hub.connectors.registry import register_action

PROVIDER = "my_provider"


@register_action("my_provider.do_thing")
def do_thing(params: dict[str, Any], ctx: ActionContext) -> ActionResult:
    target = params.get("target")
    if not target:
        raise ConnectorError("my_provider.do_thing requires `target`", retryable=False)

    if ctx.is_mock:
        ctx.mock_store.record(
            MockCall(
                timestamp=_dt.datetime.now(_dt.timezone.utc),
                tenant_id=ctx.tenant_id,
                run_id=ctx.run_id,
                step_id=ctx.step_id,
                provider=PROVIDER,
                action="do_thing",
                params={"target": target},
                result={"ok": True, "mocked": True},
            )
        )
        return ActionResult(ok=True, mocked=True, provider=PROVIDER, action="do_thing",
                            data={"target": target, "mocked": True})

    resp = httpx.post("https://api.example.com/things", json={"target": target}, timeout=15.0)
    if resp.status_code >= 500:
        raise ConnectorError(f"{resp.status_code}: {resp.text[:200]}", retryable=True)
    if resp.status_code >= 400:
        raise ConnectorError(f"{resp.status_code}: {resp.text[:200]}", retryable=False)
    return ActionResult(ok=True, provider=PROVIDER, action="do_thing",
                        data={"status": resp.status_code})
```

Then add a side-effect import to `src/revops_hub/connectors/__init__.py`:

```python
from revops_hub.connectors import my_provider  # noqa: F401
```

That's it. The action is now available as `my_provider.do_thing` in YAML
workflows, and `revops list-actions` will show it.

## Patterns to follow

- **Always implement a mock branch.** Trigger it when `ctx.is_mock` is
  true OR when the provider's credential is still the
  `__PLACEHOLDER__` value. This keeps the demo experience zero-config.
- **Use `ConnectorError(retryable=...)` to classify errors.** 5xx and
  network errors are typically retryable; 4xx and missing-parameter
  errors are not.
- **Read credentials from `ctx.settings`** (typed) rather than `os.environ`
  so tests can override them.
- **Record meaningful data in `ActionResult.data`** — the operator console
  surfaces it on the run timeline.
- **Never log raw credentials.** The Fernet cipher + `mask_secret` helper
  exist for a reason; use them in any UI/log path.

## Provider-scoped credentials

For per-tenant credentials, persist them on the `connector_accounts`
table via `ConnectorAccount.set_credentials({...})`. The accessor
`get_credentials()` returns a decrypted dict, and `masked_credentials()`
returns a UI-safe version. Look them up by `(tenant_id, provider, name)`
inside the action.
