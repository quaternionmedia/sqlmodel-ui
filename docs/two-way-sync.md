# Two-Way Data Sync

sqlmodel-ui keeps every connected browser tab in sync with the database in real time
without requiring a page reload. This document explains how the sync engine
works and how to integrate it in your own code.

---

## Architecture overview

```
Browser tab A          FastAPI / sqlmodel-ui               Database
    │                       │                            │
    │  ws://…/ws/ui/server  │                            │
    ├──── connect ─────────►│                            │
    │◄─── snapshot ─────────┤◄─── SELECT * ─────────────┤
    │                       │                            │
    │  (user edits a row)   │                            │
    ├──── mutation ────────►│                            │
    │                       ├──── UPDATE … ─────────────►│
    │◄─── patch ────────────┤                            │
    │                       │                            │
Browser tab B          (also connected)                  │
    │◄─── patch ────────────┤ (broadcast to all clients) │
    │                       │                            │
    │           (background poll detects external write) │
    │                       │◄─── SELECT * ─────────────┤
    │◄─── patch ────────────┤                            │
```

There are two complementary mechanisms:

1. **Mutation path** — edits made through the UI (or WebSocket) are applied
   immediately and broadcast as a diff to all connected clients.
2. **Poll path** — the `DataStream` poll loop re-reads the database every
   `sync_interval` seconds and broadcasts a diff if anything has changed
   externally (direct DB writes, background jobs, other services).

---

## WebSocket protocol

### Connection and snapshot

When a client opens a WebSocket connection to `ws://…/ws/ui/{model}`, the
server immediately sends a full snapshot:

```json
{
  "type": "snapshot",
  "model": "server",
  "data": [
    {"id": 1, "hostname": "web-01", "status": "active", ...},
    {"id": 2, "hostname": "db-01",  "status": "maintenance", ...}
  ]
}
```

The client should replace its entire local copy of the model's data with the
`data` array.

### Patch messages

After the snapshot, the server sends patch messages whenever rows are
created, updated, or deleted:

```json
{
  "type": "patch",
  "model": "server",
  "patches": [
    {"op": "update", "id": 1, "changes": {"status": "maintenance"}},
    {"op": "create", "id": 3, "data": {"id": 3, "hostname": "worker-01", ...}},
    {"op": "delete", "id": 5}
  ]
}
```

A single patch message may contain multiple operations (e.g. if several rows
changed between poll intervals). Apply each operation to the local data store:

| `op`     | Action |
|----------|--------|
| `update` | Merge `changes` dict into the record with matching `id` |
| `create` | Insert the full `data` dict as a new record |
| `delete` | Remove the record with matching `id` |

### Error messages

If the server cannot process a client message, it returns an error:

```json
{
  "type": "error",
  "code": 400,
  "message": "Invalid mutation operation: upsert"
}
```

Common codes:

| Code | Meaning |
|------|---------|
| `400` | Malformed JSON or unknown operation |
| `404` | Record ID not found for update/delete |

---

## Client → server mutations

Clients can send mutation messages to the server to create, update, or delete
records:

### Create

```json
{"op": "create", "data": {"hostname": "new-host", "ip_address": "10.0.0.99"}}
```

### Update

```json
{"op": "update", "id": 1, "changes": {"status": "maintenance"}}
```

### Delete

```json
{"op": "delete", "id": 1}
```

The server applies the mutation to the database, computes the diff, and
broadcasts a `patch` message to **all** connected clients (including the sender).

---

## The `DataStream` class

Each registered model has exactly one `DataStream` instance, created lazily
on the first WebSocket connection.

```
sqlmodel_ui.sync.DataStream
  ├── _clients: set[WebSocket]     — connected browser sockets
  ├── _snapshot: dict[pk, dict]    — last-known full data snapshot
  └── _poll_task: asyncio.Task     — background poll loop (started on first connect,
                                     cancelled when last client disconnects)
```

### Snapshot format

The snapshot is a dict keyed by primary key value:

```python
{
  1: {"id": 1, "hostname": "web-01", "status": "active", ...},
  2: {"id": 2, "hostname": "db-01",  "status": "maintenance", ...},
}
```

### Diff algorithm

`_compute_diff(new_snapshot)` compares the new snapshot against `_snapshot`:

- Keys present in new but not old → `{"op": "create", ...}`
- Keys present in old but not new → `{"op": "delete", ...}`
- Keys present in both with changed values → `{"op": "update", "changes": {...}}`
- Unchanged keys produce no patch entry

---

## Notifying from external code

If your background job or external process writes to the database directly,
call `notify()` to trigger an immediate diff broadcast:

```python
from sqlmodel_ui import notify
from models import Server

def background_job():
    # ... update server record in database ...
    notify(Server, server_id)
```

`notify()` is synchronous and safe to call from any context. If an asyncio
event loop is running (i.e. you are inside a FastAPI request handler or async
task), the push is scheduled as an async task. If no loop is running (e.g. a
sync background thread), the notification is queued and will be picked up by
the next poll cycle.

```python
# Inside a FastAPI endpoint:
@app.post("/deploy")
async def deploy(payload: DeploymentPayload):
    deployment = create_deployment(payload)
    notify(Deployment, deployment.id)   # immediate push to all WS clients
    return {"id": deployment.id}

# Inside a Celery / background task:
def update_server_status(server_id, new_status):
    with Session(engine) as session:
        server = session.get(Server, server_id)
        server.status = new_status
        session.commit()
    notify(Server, server_id)   # queued; delivered on next poll tick
```

---

## Lifecycle events and sync

Lifecycle event hooks fire on every mutation, including WebSocket-sourced ones.
Raise an exception inside a `on_before_*` hook to reject the write:

```python
from sqlmodel_ui import events

@events.on(Server, "on_before_delete")
def guard_active_server(record, changes):
    if record.status == "active":
        raise ValueError("Cannot delete an active server — decommission it first.")
```

The exception message is returned to the client as a `400` error and no patch
is broadcast.

---

## Serialisation

All values in snapshots and patches are JSON-serialisable. The sync engine
automatically converts Python types that `json.dumps` cannot handle:

| Python type | JSON representation |
|-------------|---------------------|
| `datetime.datetime` | ISO 8601 string (`"2024-06-01T14:00:00"`) |
| `datetime.date` | ISO 8601 date string (`"2024-06-01"`) |
| `decimal.Decimal` | `float` |
| `None` | `null` |

---

## Sync intervals and performance

The default poll interval is **2 seconds** (`ViewSpec.sync_interval = 2.0`).
For models that change rarely (e.g. config entries), increase this to reduce
database load:

```python
ViewSpec(sync_interval=30.0)   # check every 30 seconds
```

For high-frequency metric tables, consider setting a larger `page_size` and
only subscribing to the last N rows rather than the full table.

---

## JavaScript client example

A minimal browser client for the sync stream:

```javascript
const ws = new WebSocket("ws://localhost:8000/ws/ui/server");
let rows = {};

ws.onmessage = (event) => {
  const msg = JSON.parse(event.data);

  if (msg.type === "snapshot") {
    rows = Object.fromEntries(msg.data.map(r => [r.id, r]));
    renderTable(Object.values(rows));

  } else if (msg.type === "patch") {
    for (const p of msg.patches) {
      if (p.op === "create")       rows[p.id] = p.data;
      else if (p.op === "update")  Object.assign(rows[p.id], p.changes);
      else if (p.op === "delete")  delete rows[p.id];
    }
    renderTable(Object.values(rows));

  } else if (msg.type === "error") {
    console.error("sqlmodel-ui error", msg.code, msg.message);
  }
};

// Send an update mutation:
ws.send(JSON.stringify({op: "update", id: 1, changes: {status: "maintenance"}}));
```

---

## See also

- [Quickstart](quickstart.md) — zero-to-dashboard in five minutes
- [ViewSpec reference](viewspec-reference.md) — `sync_mode`, `sync_interval`, `conflict_policy`
