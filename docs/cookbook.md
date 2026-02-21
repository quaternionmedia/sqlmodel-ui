# Cookbook

Ready-to-deploy patterns for common sqlmodel-ui use cases. Each recipe is a
complete, runnable example you can copy into your own project and adapt.

---

## Cookbook explorer (interactive demo)

The fastest way to see all patterns in action is the built-in cookbook
explorer — a self-contained demo app with five models, live charts, bulk
actions, conflict detection, event hooks, and a composite ops dashboard.

```bash
# Launch the explorer (auto-seeds demo data on first run)
sqlmodel-ui cookbook

# Custom port
sqlmodel-ui cookbook --port 9000
```

Then open `http://localhost:8000/ui/dashboard`.

The source lives at [`examples/cookbook/`](../examples/cookbook/) — copy it
as a starting point for your own project.

---

## Contents

1. [Incident command centre](#1-incident-command-centre)
2. [CI/CD pipeline monitor](#2-cicd-pipeline-monitor)
3. [Media asset manager](#3-media-asset-manager)
4. [Metrics dashboard with live charts](#4-metrics-dashboard-with-live-charts)
5. [Configuration management panel](#5-configuration-management-panel)
6. [Audit log viewer (read-only)](#6-audit-log-viewer-read-only)
7. [Multi-model ops dashboard](#7-multi-model-ops-dashboard)
8. [Conflict-safe team editing](#8-conflict-safe-team-editing)
9. [Dynamic per-user ViewSpec (row-level auth)](#9-dynamic-per-user-viewspec-row-level-auth)
10. [Background job integration via notify()](#10-background-job-integration-via-notify)

---

## 1. Incident command centre

An on-call team needs to triage open incidents, bulk-resolve low-severity
alerts, and get an immediate Slack ping when a P1 is opened.

```python
# models.py
import datetime
from sqlmodel import Field, SQLModel

class Incident(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    title: str
    severity: int = 3               # 1 = critical, 5 = info
    status: str = "open"            # open | mitigated | resolved
    service: str = ""
    on_call_owner: str = ""
    affected_users: int = 0
    root_cause: str | None = None
    postmortem_done: bool = False
    opened_at: datetime.datetime = Field(default_factory=datetime.datetime.utcnow)
    resolved_at: datetime.datetime | None = None
    updated_at: datetime.datetime | None = None
```

```python
# main.py
from fastapi import FastAPI
from sqlmodel import create_engine, SQLModel

from sqlmodel_ui import mount, notify, on_event, register
from sqlmodel_ui.viewspec import ConflictPolicy, ViewSpec
from sqlmodel_ui.widgets.bulk_actions import BulkAction
from models import Incident

engine = create_engine("sqlite:///incidents.db")
SQLModel.metadata.create_all(engine)
app = FastAPI()

spec = ViewSpec(
    readonly_fields=["id", "opened_at"],
    field_order=[
        "title", "severity", "status", "service", "on_call_owner",
        "affected_users", "root_cause", "postmortem_done",
        "opened_at", "resolved_at", "id",
    ],
    bulk_actions=[
        BulkAction(
            label="Resolve selected",
            mutation={"status": "resolved"},
            confirm="{count} incident(s) marked resolved.",
        ),
        BulkAction(
            label="Mark postmortem done",
            mutation={"postmortem_done": True},
            confirm="{count} postmortem(s) completed.",
        ),
    ],
    conflict_policy=ConflictPolicy.REJECT_STALE,
    page_size=50,
)

register(Incident, engine=engine, view=spec)
mount(app)


# ── Event hooks ──────────────────────────────────────────────────────────────

@on_event(Incident, "on_after_create")
def alert_new_incident(record, changes):
    if record.severity <= 2:
        # Replace with your Slack / PagerDuty / webhook call
        print(f"[P{record.severity}] INCIDENT: {record.title} — owner: {record.on_call_owner}")
    notify(Incident, record.id)   # push to all open browsers immediately


@on_event(Incident, "on_before_delete")
def guard_open_incident(record, changes):
    if record.status == "open":
        raise ValueError("Cannot delete an open incident. Resolve it first.")
```

**What you get:**
- Live table auto-refreshing as on-call engineers update incidents
- Bulk resolve to clear alert storms quickly
- P1/P2 hook fires a notification immediately on creation
- Stale-write protection prevents two engineers overwriting each other's edits
- `GET /api/ui/incident?status=open&severity=1` for integration with dashboards

---

## 2. CI/CD pipeline monitor

Track deployments as they flow through staging and production. Get a
dashboard view and event hooks for Slack notifications on failures.

```python
# models.py
import datetime
from sqlmodel import Field, SQLModel

class Deployment(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    service: str
    version: str
    environment: str = "staging"    # staging | production
    status: str = "running"         # running | success | failed | rolled_back
    triggered_by: str = "ci-bot"
    duration_seconds: float | None = None
    notes: str | None = None
    deployed_at: datetime.datetime = Field(default_factory=datetime.datetime.utcnow)
    updated_at: datetime.datetime | None = None
```

```python
# main.py
from fastapi import FastAPI
from sqlmodel import create_engine, SQLModel

from sqlmodel_ui import mount, on_event, register
from sqlmodel_ui.viewspec import ChartSpec, ViewSpec
from sqlmodel_ui.widgets.bulk_actions import BulkAction
from models import Deployment

engine = create_engine("sqlite:///deployments.db")
SQLModel.metadata.create_all(engine)
app = FastAPI()

spec = ViewSpec(
    readonly_fields=["id", "deployed_at"],
    field_order=[
        "service", "version", "environment", "status",
        "triggered_by", "duration_seconds", "notes",
        "deployed_at", "id",
    ],
    bulk_actions=[
        BulkAction(
            label="Mark success",
            mutation={"status": "success"},
            confirm="{count} deployment(s) marked successful.",
        ),
        BulkAction(
            label="Mark failed",
            mutation={"status": "failed"},
            confirm="{count} deployment(s) marked failed.",
        ),
        BulkAction(
            label="Mark rolled back",
            mutation={"status": "rolled_back"},
            confirm="{count} deployment(s) rolled back.",
        ),
    ],
    charts=[
        ChartSpec(
            x="environment",
            y="id",
            kind="bar",
            aggregate="count",
            group_by="status",
            title="Deployments by environment and status",
        ),
    ],
    page_size=100,
)

register(Deployment, engine=engine, view=spec)
mount(app)


@on_event(Deployment, "on_after_update")
def notify_on_failure(record, changes):
    if record.status == "failed":
        print(
            f"DEPLOY FAILED: {record.service} {record.version} "
            f"in {record.environment} (triggered by {record.triggered_by})"
        )
```

**REST queries for your CI script:**

```bash
# Record a new deployment from CI
curl -X POST http://localhost:8000/api/ui/deployment \
  -H "Content-Type: application/json" \
  -d '{"service":"api","version":"v2.1.0","environment":"production","triggered_by":"github-actions"}'

# Mark it successful
curl -X PUT http://localhost:8000/api/ui/deployment/42 \
  -H "Content-Type: application/json" \
  -d '{"status":"success","duration_seconds":134.5}'

# List all failed production deployments
curl "http://localhost:8000/api/ui/deployment?status=failed&environment=production"
```

---

## 3. Media asset manager

Track uploaded files, bulk-publish approved assets, and guard against
deleting assets that are still in use.

```python
# models.py
import datetime
from sqlmodel import Field, SQLModel

class MediaAsset(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    title: str
    filename: str
    asset_type: str = "image"       # image | video | audio | document
    mime_type: str = ""
    size_bytes: int = 0
    status: str = "processing"      # processing | ready | archived | rejected
    public: bool = False
    storage_path: str = ""
    duration_seconds: float | None = None
    width_px: int | None = None
    height_px: int | None = None
    uploaded_at: datetime.datetime = Field(default_factory=datetime.datetime.utcnow)
    published_date: datetime.date | None = None
    checksum_md5: str | None = None
```

```python
# main.py
from fastapi import FastAPI
from sqlmodel import create_engine, SQLModel

from sqlmodel_ui import mount, on_event, register
from sqlmodel_ui.viewspec import ViewSpec
from sqlmodel_ui.widgets.bulk_actions import BulkAction
from models import MediaAsset

engine = create_engine("sqlite:///media.db")
SQLModel.metadata.create_all(engine)
app = FastAPI()

spec = ViewSpec(
    hidden_fields=["checksum_md5", "storage_path"],
    readonly_fields=["id", "uploaded_at", "size_bytes", "checksum_md5"],
    field_order=[
        "title", "filename", "asset_type", "mime_type",
        "status", "public", "size_bytes",
        "duration_seconds", "width_px", "height_px",
        "published_date", "uploaded_at", "id",
    ],
    bulk_actions=[
        BulkAction(
            label="Publish",
            mutation={"public": True, "status": "ready"},
            confirm="{count} asset(s) published.",
        ),
        BulkAction(
            label="Unpublish",
            mutation={"public": False},
            confirm="{count} asset(s) unpublished.",
        ),
        BulkAction(
            label="Archive",
            mutation={"status": "archived", "public": False},
            confirm="{count} asset(s) archived.",
        ),
    ],
    page_size=50,
)

register(MediaAsset, engine=engine, view=spec)
mount(app)


@on_event(MediaAsset, "on_before_delete")
def guard_public_asset(record, changes):
    if record.public:
        raise ValueError(
            f"Asset '{record.title}' is public. Unpublish it before deleting."
        )


@on_event(MediaAsset, "on_after_create")
def queue_processing(record, changes):
    # Trigger your transcoding / thumbnail pipeline here
    print(f"Queued processing for asset {record.id}: {record.filename}")
```

**Usage tip:** Use the search bar to find assets by title or filename across
thousands of records instantly. Filter by `asset_type=video` or
`status=processing` via the REST API to build integration scripts.

---

## 4. Metrics dashboard with live charts

Collect time-series metrics from servers and visualise them as live-updating
line charts alongside the raw table.

```python
# models.py
import datetime
from sqlmodel import Field, SQLModel

class Metric(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str                       # cpu_usage_pct | mem_used_gb | req_per_sec
    value: float
    unit: str = ""
    host: str = ""
    service: str = ""
    recorded_at: datetime.datetime = Field(default_factory=datetime.datetime.utcnow)
```

```python
# main.py
from fastapi import FastAPI
from sqlmodel import create_engine, SQLModel

from sqlmodel_ui import mount, register
from sqlmodel_ui.viewspec import ChartSpec, ViewSpec
from models import Metric

engine = create_engine("sqlite:///metrics.db")
SQLModel.metadata.create_all(engine)
app = FastAPI()

spec = ViewSpec(
    readonly_fields=["id", "recorded_at"],
    field_order=["name", "value", "unit", "host", "service", "recorded_at", "id"],
    charts=[
        ChartSpec(
            x="recorded_at",
            y="value",
            kind="line",
            group_by="name",
            aggregate="mean",
            title="Average metric value over time",
        ),
        ChartSpec(
            x="host",
            y="value",
            kind="bar",
            group_by="name",
            aggregate="mean",
            title="Average by host",
        ),
    ],
    sync_interval=5.0,              # refresh charts every 5 s
    page_size=200,
)

register(Metric, engine=engine, view=spec)
mount(app)
```

**Ingest metrics from any source via the REST API:**

```python
import httpx, datetime

BASE = "http://localhost:8000/api/ui"

def record_metric(name, value, unit, host):
    httpx.post(f"{BASE}/metric", json={
        "name": name,
        "value": value,
        "unit": unit,
        "host": host,
        "recorded_at": datetime.datetime.utcnow().isoformat(),
    })

# Call from your monitoring agent, cron job, etc.
record_metric("cpu_usage_pct", 42.7, "percent", "web-01")
record_metric("mem_used_gb",    14.2, "gb",      "web-01")
```

**Filter charts to a single host via URL:**

```bash
# View only web-01 metrics in the REST API
curl "http://localhost:8000/api/ui/metric?host=web-01&name=cpu_usage_pct"
```

---

## 5. Configuration management panel

Manage per-environment config entries, mask secret values, and bulk-activate
or deactivate config sets during a deploy.

```python
# models.py
import datetime
from sqlmodel import Field, SQLModel

class ConfigEntry(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    key: str
    value: str
    environment: str = "production"  # production | staging | global
    service: str = ""
    active: bool = True
    secret: bool = False             # UI hint: value should be masked
    description: str = ""
    updated_at: datetime.datetime | None = None
```

```python
# main.py
from fastapi import FastAPI
from sqlmodel import create_engine, SQLModel

from sqlmodel_ui import mount, on_event, register
from sqlmodel_ui.viewspec import ConflictPolicy, ViewSpec
from sqlmodel_ui.widgets.bulk_actions import BulkAction
from models import ConfigEntry

engine = create_engine("sqlite:///config.db")
SQLModel.metadata.create_all(engine)
app = FastAPI()

spec = ViewSpec(
    readonly_fields=["id", "updated_at"],
    field_order=[
        "key", "value", "environment", "service",
        "active", "secret", "description", "updated_at", "id",
    ],
    bulk_actions=[
        BulkAction(
            label="Activate",
            mutation={"active": True},
            confirm="{count} config entry/entries activated.",
        ),
        BulkAction(
            label="Deactivate",
            mutation={"active": False},
            confirm="{count} config entry/entries deactivated.",
        ),
    ],
    conflict_policy=ConflictPolicy.REJECT_STALE,
    page_size=100,
)

register(ConfigEntry, engine=engine, view=spec)
mount(app)


@on_event(ConfigEntry, "on_after_update")
def audit_config_change(record, changes):
    # Write to your audit log or emit a change event
    print(
        f"CONFIG CHANGED: {record.key} [{record.environment}]"
        f" → active={record.active}"
    )
```

**Tip:** Filter by environment in the browser search bar or via REST:
`GET /api/ui/configentry?environment=production&active=true`

---

## 6. Audit log viewer (read-only)

Expose an append-only table of audit events. No editing or deletion allowed.
The filter bar and search make it easy to find events for a specific user or
resource.

```python
# models.py
import datetime
from sqlmodel import Field, SQLModel

class AuditLog(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    actor: str                       # user or service that performed the action
    action: str                      # created | updated | deleted | login | export
    resource_type: str               # Model name
    resource_id: str                 # PK of the affected record (as string)
    detail: str = ""                 # human-readable summary
    ip_address: str = ""
    occurred_at: datetime.datetime = Field(default_factory=datetime.datetime.utcnow)
```

```python
# main.py
from fastapi import FastAPI
from sqlmodel import create_engine, SQLModel

from sqlmodel_ui import mount, register
from sqlmodel_ui.viewspec import ViewSpec
from models import AuditLog

engine = create_engine("sqlite:///audit.db")
SQLModel.metadata.create_all(engine)
app = FastAPI()

spec = ViewSpec(
    # Entire model is read-only — no editing, no deleting
    readonly_fields=[
        "id", "actor", "action", "resource_type", "resource_id",
        "detail", "ip_address", "occurred_at",
    ],
    row_actions=["view"],           # view-only; no edit or delete buttons
    field_order=[
        "occurred_at", "actor", "action", "resource_type",
        "resource_id", "detail", "ip_address", "id",
    ],
    page_size=100,
)

register(AuditLog, engine=engine, view=spec)
mount(app)
```

**Append events from application code:**

```python
import httpx

def log_event(actor, action, resource_type, resource_id, detail=""):
    httpx.post("http://localhost:8000/api/ui/auditlog", json={
        "actor": actor,
        "action": action,
        "resource_type": resource_type,
        "resource_id": str(resource_id),
        "detail": detail,
    })

log_event("alice", "updated", "Server", 7, "status changed to maintenance")
```

**Search by actor or action via REST:**
`GET /api/ui/auditlog?actor=alice&action=deleted`

---

## 7. Multi-model ops dashboard

Show four model tables side-by-side on a single `/ui/dashboard` page without
leaving a tab-per-model workflow.

```python
# main.py  (extends any of the recipes above)
from fastapi import FastAPI
from sqlmodel import create_engine, SQLModel
from panel.io.fastapi import add_applications

from sqlmodel_ui import mount, register
from sqlmodel_ui.viewspec import ViewRef
from sqlmodel_ui.views.composite import build_composite_app
from models import Server, Incident, Deployment, Metric

engine = create_engine("sqlite:///ops.db")
SQLModel.metadata.create_all(engine)
app = FastAPI()

# Register models with their individual specs (omitted for brevity)
register(Server,     engine=engine)
register(Incident,   engine=engine)
register(Deployment, engine=engine)
register(Metric,     engine=engine)

# Mount per-model Panel apps at /ui/server, /ui/incident, etc.
mount(app)

# Also mount a composite dashboard at /ui/dashboard
dashboard = build_composite_app(
    rows=[
        # Row 1: servers and open incidents side-by-side
        [
            ViewRef(Server,   view="table", limit=10),
            ViewRef(Incident, view="table",
                    filters={"status": "open"}, limit=10),
        ],
        # Row 2: recent deployments and a metrics chart
        [
            ViewRef(Deployment, view="table", limit=5),
            ViewRef(Metric,     view="chart"),
        ],
    ],
    title="Ops Dashboard",
)

add_applications({"/ui/dashboard": dashboard}, app)
```

Open `http://localhost:8000/ui/dashboard` for the combined view.
Each cell is a live-updating card linked to its own model's full page.

---

## 8. Conflict-safe team editing

When multiple team members edit the same records concurrently, use
`ConflictPolicy.REJECT_STALE` to detect and surface conflicts rather than
silently overwriting each other's changes.

```python
# models.py
import datetime
from sqlmodel import Field, SQLModel

class Ticket(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    title: str
    assignee: str = ""
    status: str = "open"
    priority: int = 3
    notes: str = ""
    # updated_at is REQUIRED for REJECT_STALE
    updated_at: datetime.datetime | None = Field(default=None)
```

```python
# main.py
from fastapi import FastAPI
from sqlmodel import create_engine, SQLModel

from sqlmodel_ui import mount, register
from sqlmodel_ui.viewspec import ConflictPolicy, ViewSpec
from models import Ticket

engine = create_engine("sqlite:///tickets.db")
SQLModel.metadata.create_all(engine)
app = FastAPI()

spec = ViewSpec(
    readonly_fields=["id"],
    # updated_at shown read-only so users can see when the record last changed
    readonly_fields=["id", "updated_at"],
    conflict_policy=ConflictPolicy.REJECT_STALE,
    page_size=50,
)

register(Ticket, engine=engine, view=spec)
mount(app)
```

**How conflicts surface:**

- **Panel UI:** The form will show an error alert if the record was modified
  between when the user opened the edit form and when they saved.
- **REST PUT:** Returns `409 Conflict` with `"error": "stale_write"` and the
  current server-side record so your client can present a merge UI.
- **WebSocket:** Returns `{"type": "error", "code": 409, "message": "..."}`.

`updated_at` is **auto-stamped** on every create and update — no manual
`datetime.utcnow()` calls needed in your application code.

**Verify REJECT_STALE is configured correctly:**

```bash
sqlmodel-ui doctor -v
# → conflict : reject_stale
# If updated_at is missing: [warn] Ticket: ConflictPolicy.REJECT_STALE
#                                    requires an 'updated_at: datetime' field
```

---

## 9. Dynamic per-user ViewSpec (row-level auth)

Control which fields are visible or editable based on the incoming HTTP
request — for example, hide sensitive fields from read-only users.

```python
# main.py
from fastapi import FastAPI, Request
from sqlmodel import create_engine, SQLModel

from sqlmodel_ui import mount, register
from sqlmodel_ui.viewspec import ViewSpec
from models import Server

engine = create_engine("sqlite:///servers.db")
SQLModel.metadata.create_all(engine)
app = FastAPI()


def server_spec_factory(request: Request) -> ViewSpec:
    """Return a ViewSpec tailored to the current user's role."""
    # Replace with your actual auth logic
    is_admin = request.headers.get("X-User-Role") == "admin"

    if is_admin:
        return ViewSpec(
            readonly_fields=["id"],
            row_actions=["view", "edit", "delete"],
        )
    else:
        return ViewSpec(
            # Non-admins cannot see IP addresses or delete records
            hidden_fields=["ip_address"],
            readonly_fields=["id", "hostname", "environment", "role",
                             "cpu_cores", "ram_gb", "disk_gb", "os",
                             "managed", "last_seen", "commissioned_on"],
            row_actions=["view"],
        )


# Pass the factory callable instead of a ViewSpec instance
register(Server, engine=engine, view=server_spec_factory)
mount(app)
```

The factory is called once per REST request, so auth context is always fresh.
Panel apps call it once per page load.

---

## 10. Background job integration via notify()

When a background worker (Celery, APScheduler, a cron job) writes directly
to the database, call `notify()` to push an immediate WebSocket update to
all connected browser tabs — no polling delay.

```python
# worker.py  (runs in a separate process / thread)
import datetime
import httpx

BASE = "http://localhost:8000/api/ui"


def process_upload(asset_id: int, storage_path: str, checksum: str):
    """Called by your upload worker after processing a media file."""
    # 1. Write the result directly to the database (your own code)
    # ...

    # 2. Update the record via REST so sqlmodel-ui fires on_after_update hooks
    httpx.put(f"{BASE}/mediaasset/{asset_id}", json={
        "status": "ready",
        "storage_path": storage_path,
        "checksum_md5": checksum,
    })

    # 3. If you wrote directly to the DB instead, use /notify to push an update
    httpx.post(f"{BASE}/mediaasset/notify", json={"ids": [asset_id]})
```

Or use the Python API from within the same process:

```python
# main.py — background task in the same process as the FastAPI app
import asyncio
from sqlmodel_ui import notify
from models import MediaAsset

async def finish_processing(asset_id: int):
    # Write directly with SQLModel...
    from sqlmodel import Session
    from main import engine
    with Session(engine) as session:
        asset = session.get(MediaAsset, asset_id)
        asset.status = "ready"
        session.add(asset)
        session.commit()

    # Push WebSocket patch immediately to all browsers
    notify(MediaAsset, asset_id)
```

`notify()` is safe to call from sync or async code. It queues a diff for the
`DataStream` poll loop, which broadcasts within `sync_interval` seconds.

---

## See also

- [Quickstart](quickstart.md) — zero-to-dashboard in five minutes
- [ViewSpec reference](viewspec-reference.md) — full configuration API
- [Events reference](events-reference.md) — lifecycle hooks
- [REST API reference](rest-api.md) — JSON endpoints and server-side filters
- [Architecture overview](architecture.md) — how the pieces fit together
