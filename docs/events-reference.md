# Events Reference

The sqlmodel-ui event system provides synchronous lifecycle hooks that fire on every
write path — REST API, WebSocket mutation, and Panel form submission.

---

## Available events

| Event | Fires | `changes` value |
|-------|-------|-----------------|
| `on_before_create` | Before a new record is inserted | `dict` of field values to be written |
| `on_after_create`  | After the record is committed    | `dict` of field values that were written |
| `on_before_update` | Before field values are changed  | `dict` of fields being changed |
| `on_after_update`  | After the update is committed    | `dict` of fields that were changed |
| `on_before_delete` | Before the record is removed     | `{}` (empty dict) |
| `on_after_delete`  | After the record is removed      | `None` |

`on_before_*` hooks run **inside** the database transaction. Raising an
exception aborts the write.

`on_after_*` hooks run **after** the transaction commits. Exceptions are
caught and logged; they cannot roll back the write.

---

## Registering a hook

### Preferred: top-level import

```python
from sqlmodel_ui import on_event
from models import Server

@on_event(Server, "on_after_create")
def welcome_new_server(record: Server, changes: dict):
    print(f"New server: {record.hostname}")
```

### Alternative: events sub-module

```python
from sqlmodel_ui import events
from models import Server

@events.on_event(Server, "on_after_update")
def log_status_change(record: Server, changes: dict):
    if "status" in changes:
        print(f"{record.hostname} → {changes['status']}")
```

Both are equivalent. The decorator returns the original function unchanged,
so it can be used on module-level functions or methods.

---

## Handler signature

Every handler receives exactly two positional arguments:

```python
def my_handler(record, changes):
    ...
```

| Argument  | Type | Notes |
|-----------|------|-------|
| `record`  | SQLModel instance | The affected record. For `on_after_delete`, this is the record *as it was* before deletion. |
| `changes` | `dict` or `None` | Fields that were written (`on_before/after_create/update`), empty dict (`on_before_delete`), or `None` (`on_after_delete`). |

```python
@on_event(Server, "on_after_update")
def audit(record, changes):
    # record is the fully updated Server instance
    # changes is {"status": "maintenance"} if only status changed
    for field, new_val in changes.items():
        print(f"  {field}: → {new_val}")
```

---

## Rejecting a write

Raise any exception inside an `on_before_*` hook to abort the operation.
The exception message is returned to the caller as an error.

```python
@on_event(Server, "on_before_delete")
def guard_active(record, changes):
    if record.status == "active":
        raise ValueError(
            f"Cannot delete active server '{record.hostname}'. "
            "Decommission it first."
        )
```

REST callers receive an HTTP 500 response with the exception message.
WebSocket callers receive:

```json
{"type": "error", "message": "Cannot delete active server 'web-01'. Decommission it first."}
```

> **Tip:** Raise `ValueError` for user-facing validation errors; reserve
> other exception types for genuine unexpected failures.

---

## Triggering an immediate WebSocket push

After mutating data through external code (background jobs, migrations,
other services), call `notify()` to push the changes to all connected browsers:

```python
from sqlmodel_ui import notify
from models import Server

def background_health_check(server_id: int):
    # ... update server.last_seen in DB ...
    notify(Server, server_id)      # single ID
    notify(Server, [server_id])    # list of IDs also accepted
```

`notify()` is safe to call from any context:

- **Inside a FastAPI async handler** — schedules an immediate asyncio push task.
- **Inside a sync function / background thread** — queues the notification;
  delivered on the next DataStream poll tick (within `sync_interval` seconds).

---

## Multiple handlers per event

Any number of handlers can be registered for the same event. They run in
registration order:

```python
@on_event(Deployment, "on_after_create")
def log_deployment(record, changes):
    logger.info("Deploy started: %s v%s", record.service_id, record.version)

@on_event(Deployment, "on_after_create")
def notify_slack(record, changes):
    slack.post(f"Deploying version {record.version} to {record.environment}")

@on_event(Deployment, "on_after_create")
def push_ws_update(record, changes):
    notify(Deployment, record.id)
```

---

## Error handling in hooks

`on_after_*` hooks are wrapped in a try/except. A failing hook is logged
(`sqlmodel-ui: exception in event handler ...`) but does **not** raise to the caller
or affect other hooks:

```python
@on_event(Server, "on_after_create")
def send_alert(record, changes):
    # If this fails, the create still succeeded and other hooks still run
    requests.post("https://hooks.slack.com/…", json={"text": record.hostname})
```

`on_before_*` hooks are **not** wrapped — any exception propagates and aborts
the write. This is intentional: pre-write validation must be able to block
the operation.

---

## Testing hooks

Register hooks early (at module import time) and they will fire during tests.
To prevent cross-test pollution, clear handlers between tests:

```python
# conftest.py
import pytest
from sqlmodel_ui import events as _events
from collections import defaultdict

@pytest.fixture(autouse=True)
def clear_hooks():
    _events._handlers.clear()
    yield
    _events._handlers.clear()
```

Testing a guard hook:

```python
def test_guard_blocks_delete_of_active_server(seeded_engine):
    from sqlmodel_ui import on_event
    from sqlmodel_ui.sync import Mutation

    guarded = []

    @on_event(Server, "on_before_delete")
    def guard(record, changes):
        if record.status == "active":
            guarded.append(record.hostname)
            raise ValueError("Cannot delete active server.")

    with pytest.raises(Exception):
        Mutation("delete", 1, {}).apply(Server, seeded_engine)

    assert guarded == ["web-01"]
```

---

## Full example

```python
import logging
from sqlmodel_ui import on_event, notify
from models import Deployment, Incident, Server

logger = logging.getLogger(__name__)


# ----- Guard: block deletion of active servers -----

@on_event(Server, "on_before_delete")
def guard_active_server(record, changes):
    if record.status == "active":
        raise ValueError(
            f"Cannot delete active server '{record.hostname}'. "
            "Set status to 'decommissioned' first."
        )


# ----- Audit log: record every status change -----

@on_event(Server, "on_after_update")
def audit_status_change(record, changes):
    if "status" in changes:
        logger.info(
            "SERVER STATUS CHANGE: %s → %s",
            record.hostname,
            changes["status"],
        )


# ----- Alert: log P0 production deployment failures -----

@on_event(Deployment, "on_after_create")
def alert_on_failure(record, changes):
    if record.status == "failed" and record.environment == "production":
        logger.warning(
            "DEPLOYMENT FAILED in production: service_id=%s version=%s",
            record.service_id,
            record.version,
        )


# ----- Notify: push every new deployment to WS clients -----

@on_event(Deployment, "on_after_create")
def push_new_deployment(record, changes):
    notify(Deployment, record.id)


# ----- Notify: push incident updates to WS clients -----

@on_event(Incident, "on_after_update")
def push_incident_update(record, changes):
    notify(Incident, record.id)
```

---

## See also

- [Quickstart](quickstart.md) — getting started
- [Two-way sync engine](two-way-sync.md) — how `notify()` triggers WS pushes
- [ViewSpec reference](viewspec-reference.md) — `readonly_fields` and conflict policy
- [REST API reference](rest-api.md) — HTTP endpoints
