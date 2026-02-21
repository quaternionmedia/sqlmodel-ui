# sqlmodel-ui

**A UI/UX integration layer for SQLModel + FastAPI codebases, powered by Panel.js**

`sqlmodel-ui` provides a drop-in visualization and interaction layer. If your codebase already uses SQLModel and FastAPI, you can render dashboards, forms, and data views with minimal configuration. No frontend rewrite required.

---

## Architecture Overview

```
┌─────────────────────────────────────────────┐
│  Consumer Codebases (your existing repos)   │
│  SQLModel definitions + FastAPI routers     │
└──────────────┬──────────────────────────────┘
               │ registers models & routes
               ▼
┌─────────────────────────────────────────────────────────┐
│  sqlmodel-ui                                                  │
│  ┌─────────────┐ ┌──────────┐ ┌──────────┐ ┌────────┐ │
│  │ ModelBridge  │ │ ViewSpec │ │ Panel.js │ │ Sync   │ │
│  │ (introspect) │ │ (config) │ │ (render) │ │ Engine │ │
│  └──────┬──────┘ └────┬─────┘ └────┬─────┘ └───┬────┘ │
│         └──────┬───────┘            │           │      │
│                ▼                    ▼           │      │
│         ┌────────────┐      ┌───────────┐      │      │
│         │ FastAPI     │◄────│ WebSocket │◄─────┘      │
│         │ /ui routes  │     │ /ws/ui    │             │
│         └─────────────┘     └───────────┘             │
└─────────────────────────────────────────────────────────┘
          ▲                          │
          │      two-way data flow   │
          └──────────────────────────┘
```

**Core idea**: `sqlmodel-ui` introspects your SQLModel classes, generates Panel.js components automatically, and mounts them as routes on your existing FastAPI app. The sync engine keeps UI state and database state consistent across clients in real time.

---

## Repo Structure

```
sqlmodel-ui/
├── src/
│   └── sqlmodel_ui/
│       ├── __init__.py              # Public API surface
│       ├── bridge.py                # SQLModel introspection → ModelMeta
│       ├── sync.py                  # Two-way data sync engine
│       ├── events.py                # Event bus for model changes
│       ├── views/
│       │   ├── __init__.py          # View registry
│       │   ├── base.py              # BaseView — subclass to create custom views
│       │   ├── table.py             # Tabular data view (default)
│       │   ├── form.py              # Create/edit forms
│       │   ├── detail.py            # Single-record detail
│       │   ├── chart.py             # Aggregation/time-series
│       │   └── composite.py         # Multi-view compositions
│       ├── widgets/
│       │   ├── __init__.py          # Widget registry
│       │   ├── filters.py           # Reusable filter bar widget
│       │   ├── search.py            # Full-text search widget
│       │   ├── bulk_actions.py      # Bulk select + action toolbar
│       │   └── status_badge.py      # Enum/status field renderer
│       ├── plugins/
│       │   ├── __init__.py          # Plugin loader
│       │   └── hooks.py             # Lifecycle hook definitions
│       ├── layout.py                # Page chrome, nav, theme
│       ├── router.py                # FastAPI route generation
│       └── panel_app.py             # Panel server integration
├── examples/
│   ├── minimal/                     # 15-line integration
│   ├── multi_model/                 # Relationships & nav
│   ├── custom_views/                # ViewSpec overrides
│   ├── realtime_dashboard/          # WebSocket sync demo
│   ├── plugin_example/              # Custom plugin
│   └── cookbook/                     # Pattern recipes (see Cookbook)
├── docs/
│   ├── quickstart.md
│   ├── integration-guide.md
│   ├── two-way-sync.md
│   ├── viewspec-reference.md
│   ├── modularity.md
│   ├── plugin-guide.md
│   ├── cookbook.md
│   └── faq.md
├── tests/
├── pyproject.toml
└── README.md
```

---

## Phase 1 — Foundation

**Goal**: Introspect a single SQLModel class and render a read-only table in Panel.js through FastAPI.

### Steps

1. **Set up the repo scaffold**
   - `pyproject.toml` with dependencies: `sqlmodel`, `fastapi`, `panel`, `bokeh`, `uvicorn`
   - Namespace package `sqlmodel_ui`

2. **Build `bridge.py` — the ModelBridge**
   - Accept any `SQLModel` subclass
   - Extract field names, types, constraints, and relationships via `model_fields` and `__sqlmodel_relationships__`
   - Output a normalized `ModelMeta` dataclass: `{field_name, python_type, nullable, default, foreign_key, description}`

3. **Build `views/table.py` — default table view**
   - Consume `ModelMeta` to generate a `panel.widgets.Tabulator` config
   - Wire column types: `str→TextEditor`, `int→NumberEditor`, `datetime→DateEditor`, `bool→CheckboxEditor`
   - Fetch data from the FastAPI endpoint (see next step)

4. **Build `router.py` — automatic route generation**
   - Given a SQLModel class and a `Session` dependency, generate:
     - `GET /ui/{model_name}` — serves the Panel app
     - `GET /api/ui/{model_name}` — JSON data endpoint (paginated)
   - Mount onto the consumer's existing `FastAPI` app instance

5. **Create `examples/minimal/`**
   - A single `main.py` demonstrating the full integration in ~15 lines:

```python
from fastapi import FastAPI
from sqlmodel import SQLModel, Field, Session, create_engine
from sqlmodel_ui import register, mount

class Server(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    hostname: str
    ip_address: str
    status: str = "active"

engine = create_engine("sqlite:///servers.db")
app = FastAPI()

register(Server, engine=engine)
mount(app)
```

### Exit criteria

- `uvicorn main:app` renders a sortable, paginated table of `Server` records at `/ui/server`
- Zero configuration beyond `register()` and `mount()`

---

## Phase 2 — CRUD & Forms

**Goal**: Generate create/edit forms from model metadata. Enable write operations.

### Steps

1. **Build `views/form.py`**
   - Generate Panel `widgets` per field type from `ModelMeta`
   - Validate inputs against SQLModel field constraints (min/max, regex, required)
   - Submit via `POST /api/ui/{model_name}` / `PUT /api/ui/{model_name}/{id}`

2. **Extend `router.py` with write endpoints**
   - `POST /api/ui/{model_name}` — create
   - `PUT /api/ui/{model_name}/{id}` — update
   - `DELETE /api/ui/{model_name}/{id}` — delete
   - All endpoints use the consumer's existing `Session` dependency

3. **Build `views/detail.py`**
   - Single-record view with edit-in-place toggle
   - Render foreign key fields as linked navigation

4. **Add `ViewSpec` configuration object**
   - Allow consumers to override defaults per model:

```python
register(Server, engine=engine, view=ViewSpec(
    readonly_fields=["id", "created_at"],
    hidden_fields=["internal_token"],
    field_order=["hostname", "ip_address", "status"],
))
```

### Exit criteria

- Users can create, read, update, and delete records from the browser
- `ViewSpec` overrides work without touching `sqlmodel-ui` internals

---

## Phase 3 — Two-Way Data Interaction

**Goal**: Enable real-time bidirectional sync between the UI and the database. Changes in the browser propagate to the database; changes in the database (from API calls, scripts, other services) propagate to all connected browsers.

### Concepts

The sync engine introduces three primitives:

- **DataStream** — a reactive wrapper around a SQLModel query. When the underlying data changes, all subscribers receive a patch (not a full reload).
- **Mutation** — a structured write intent from the UI. Mutations are validated, applied, and broadcast as a single transaction.
- **EventBus** — a pub/sub channel scoped to a model. Consumers can subscribe to lifecycle events (`on_create`, `on_update`, `on_delete`) from their own code.

```
Browser A ──mutation──▶ FastAPI ──▶ DB ──event──▶ EventBus
Browser B ◀──patch─── WebSocket ◀──────────────────┘
Browser C ◀──patch─── WebSocket ◀──────────────────┘
```

### Steps

1. **Build `sync.py` — the DataStream**
   - Wraps a SQLModel `select()` statement
   - Tracks connected clients via WebSocket sessions
   - On mutation: validate → apply to DB → diff previous state → broadcast JSON patch to subscribers
   - Configurable poll-vs-push: `SyncMode.WEBSOCKET` (default) or `SyncMode.POLL` for environments that can't do WebSocket

2. **Build `events.py` — the EventBus**
   - Model-scoped event channels
   - Built-in events: `on_before_create`, `on_after_create`, `on_before_update`, `on_after_update`, `on_before_delete`, `on_after_delete`
   - Consumer hook registration:

```python
from sqlmodel_ui import on_event

@on_event(Server, "on_after_update")
def notify_monitoring(record: Server, changes: dict):
    """Called whenever a Server record is updated, from any source."""
    if "status" in changes:
        send_alert(f"{record.hostname} status → {record.status}")
```

3. **Extend `router.py` with WebSocket endpoint**
   - `WS /ws/ui/{model_name}` — bidirectional channel
   - Client sends: mutation messages (create/update/delete payloads)
   - Server sends: patch messages (field-level diffs), error messages (validation failures)
   - Automatic reconnect with state reconciliation on the client side

4. **Conflict resolution**
   - Default strategy: last-write-wins with server timestamp
   - Optional `ConflictPolicy` per model:
     - `LAST_WRITE_WINS` — default, simplest
     - `REJECT_STALE` — reject if client's `updated_at` doesn't match DB, return 409 with current state
     - `MERGE_FIELDS` — apply non-conflicting field changes, flag conflicts for manual resolution
   - Configuration:

```python
register(Server, engine=engine, view=ViewSpec(
    conflict_policy=ConflictPolicy.REJECT_STALE,
))
```

5. **Optimistic UI updates**
   - Mutations apply immediately in the local UI
   - If the server rejects (validation, conflict), the UI rolls back and displays the error inline
   - Pending mutations show a subtle "saving..." indicator

6. **External write detection**
   - For changes originating outside `sqlmodel-ui` (direct SQL, other API calls, migration scripts):
   - Option A: Poll-based — DataStream polls at a configurable interval (`sync_interval=2.0` seconds)
   - Option B: DB trigger-based — consumer registers a notify function that `sqlmodel-ui` listens to (Postgres `LISTEN/NOTIFY`, SQLite WAL hook)
   - Option C: Explicit push — consumer calls `sqlmodel_ui.notify(Server, record_id)` after their own writes

```python
# Option C example: tell sqlmodel-ui about an external write
from sqlmodel_ui import notify

def your_existing_endpoint(server_id: int, session: Session):
    server = session.get(Server, server_id)
    server.status = "maintenance"
    session.commit()
    notify(Server, server.id)  # all connected browsers update
```

### Exit criteria

- Editing a record in Browser A is visible in Browser B within 1 second
- External writes (direct API, scripts) propagate to connected browsers
- `ConflictPolicy.REJECT_STALE` correctly returns 409 on stale writes
- EventBus hooks fire on all write paths (UI, API, external notify)

---

## Phase 4 — Multi-Model & Relationships

**Goal**: Support registering multiple models with navigable foreign key relationships.

### Steps

1. **Extend `register()` to accept multiple models**
   - Build a model registry with dependency graph
   - Auto-detect relationships via `Relationship()` and `foreign_key` fields

2. **Build `layout.py` — navigation and page chrome**
   - Auto-generate sidebar nav from registered models
   - Breadcrumb trail for relationship traversal
   - Configurable theme (light/dark, accent color)

3. **Relationship rendering**
   - Foreign key fields render as clickable links to the related record
   - Detail views show inline related tables (e.g., a `Server` detail shows its `Service` children)

4. **Cascading sync for relationships**
   - When a parent record updates, child DataStreams re-evaluate
   - Relationship-aware patches: updating a `Server.status` to "decommissioned" can trigger a UI hint on its child `Service` records

5. **Create `examples/multi_model/`**
   - Demonstrate 3-4 related models with full nav

### Exit criteria

- Navigating between related models works without page reloads
- Sidebar reflects all registered models
- Relationship changes propagate through the sync engine

---

## Phase 5 — Visualization & Charts

**Goal**: Provide aggregation and time-series views for numeric/datetime fields.

### Steps

1. **Build `views/chart.py`**
   - Auto-detect plottable fields from `ModelMeta` (numeric, datetime)
   - Default chart types: bar (categorical counts), line (time-series), scatter (two numerics)
   - Use `panel.pane.Bokeh` for rendering
   - Charts subscribe to DataStream — they update live as data changes

2. **Extend `ViewSpec` for chart config**

```python
register(Metric, engine=engine, view=ViewSpec(
    charts=[
        ChartSpec(x="timestamp", y="cpu_usage", kind="line"),
        ChartSpec(x="status", y="count", kind="bar", aggregate="count"),
    ]
))
```

3. **Dashboard composition**
   - Allow a `DashboardSpec` that arranges multiple model views in a grid layout
   - Consumers define layout, `sqlmodel-ui` handles rendering

### Exit criteria

- Chart views render alongside table views and update in real time
- Dashboard layouts are composable from `ViewSpec` and `ChartSpec`

---

## Phase 6 — Modularity & Plugin System

**Goal**: Make `sqlmodel-ui` extensible without forking. Consumers and the community can add views, widgets, and behaviors as plugins.

### Module System

Every first-party component (`table`, `form`, `chart`, etc.) is built on the same extension points available to consumers. Nothing is special-cased.

#### BaseView — the view contract

All views implement `BaseView`. To create a custom view, subclass it:

```python
from sqlmodel_ui.views.base import BaseView
from sqlmodel_ui.bridge import ModelMeta
import panel as pn

class KanbanView(BaseView):
    """Renders records as a kanban board grouped by a status field."""

    name = "kanban"

    def __init__(self, meta: ModelMeta, group_field: str = "status"):
        super().__init__(meta)
        self.group_field = group_field

    def render(self, data: list[dict]) -> pn.viewable.Viewable:
        groups = {}
        for record in data:
            key = record.get(self.group_field, "unknown")
            groups.setdefault(key, []).append(record)
        columns = [self._make_column(k, v) for k, v in groups.items()]
        return pn.Row(*columns)

    def on_mutation(self, record_id, changes: dict):
        """Called by the sync engine when a record changes."""
        # Re-sort into correct column
        ...
```

Register custom views:

```python
register(Ticket, engine=engine, view=ViewSpec(
    views=["table", KanbanView(group_field="priority")],
))
```

#### Widget Registry

Widgets are field-level renderers. Override how any field type is displayed:

```python
from sqlmodel_ui.widgets import register_widget
import panel as pn

@register_widget("status_field")
def status_badge(value: str, meta: FieldMeta) -> pn.viewable.Viewable:
    colors = {"active": "green", "warning": "orange", "critical": "red"}
    return pn.pane.HTML(
        f'<span class="badge" style="background:{colors.get(value, "gray")}">'
        f'{value}</span>'
    )

# Use it
register(Server, engine=engine, view=ViewSpec(
    field_widgets={"status": "status_badge"},
))
```

#### Plugin System

Plugins bundle views, widgets, event hooks, and static assets into a single installable package.

```python
# my_plugin/__init__.py
from sqlmodel_ui.plugins import PluginSpec

plugin = PluginSpec(
    name="sqlmodel-ui-kanban",
    views=[KanbanView],
    widgets=[status_badge],
    hooks={"Server.on_after_update": notify_monitoring},
    static_dir="my_plugin/static",  # custom CSS/JS
)
```

```python
# Consumer's main.py
from sqlmodel_ui import mount
from my_plugin import plugin

mount(app, plugins=[plugin])
```

Plugin discovery also works via entry points:

```toml
# my_plugin/pyproject.toml
[project.entry-points."sqlmodel_ui.plugins"]
kanban = "my_plugin:plugin"
```

Then `sqlmodel-ui` auto-discovers installed plugins. No explicit import needed.

### Steps

1. **Define `BaseView` abstract class** with `render()`, `on_mutation()`, and `get_config()` methods
2. **Refactor all built-in views** to subclass `BaseView` — prove the contract works
3. **Build widget registry** with `register_widget()` / `get_widget()` and type-based fallback chain
4. **Build plugin loader** that reads entry points and merges plugin specs into the app config
5. **Lifecycle hooks in `plugins/hooks.py`** — `on_mount`, `on_register`, `on_request`, `on_render`
6. **Create `examples/plugin_example/`** — a standalone plugin package with its own `pyproject.toml`

### Exit criteria

- A third-party plugin installed via `pip install sqlmodel-ui-kanban` auto-registers without code changes
- All built-in views pass the same `BaseView` contract tests as custom views
- Widget overrides apply without modifying `sqlmodel-ui` source

---

## Phase 7 — Hardening & Developer Experience

**Goal**: Make integration frictionless for new adopters.

### Steps

1. **Error messages that teach**
   - Every error raised by `sqlmodel-ui` includes a fix suggestion
   - Example: `"Model 'Server' has no primary key. Add 'id: int | None = Field(primary_key=True)' to your model."`

2. **`sqlmodel-ui doctor` CLI command**
   - Validates all registered models
   - Checks Panel/Bokeh version compatibility
   - Reports missing dependencies
   - Tests WebSocket connectivity
   - Validates plugin compatibility

3. **Write docs**
   - `quickstart.md` — zero to dashboard in 5 minutes
   - `integration-guide.md` — adding `sqlmodel-ui` to an existing codebase
   - `two-way-sync.md` — how the sync engine works, configuration, conflict policies
   - `viewspec-reference.md` — full API reference for `ViewSpec`, `ChartSpec`, `DashboardSpec`
   - `modularity.md` — BaseView, widget registry, plugin system
   - `plugin-guide.md` — building and publishing a plugin
   - `cookbook.md` — pattern recipes (see Cookbook below)
   - `faq.md` — "Will this conflict with my existing routes?", "Can I use my own auth middleware?", etc.

4. **Ensure non-invasive integration**
   - `mount()` only adds `/ui/*`, `/api/ui/*`, and `/ws/ui/*` routes — no collision with existing app routes
   - All Panel assets served from a configurable prefix
   - Consumer's auth middleware applies automatically to `sqlmodel-ui` routes

5. **Testing**
   - Unit tests for `bridge.py` introspection across common field types
   - Integration tests with `httpx.AsyncClient` for route generation
   - WebSocket integration tests for sync engine
   - Plugin contract tests (any `BaseView` subclass must pass)
   - Visual regression snapshots for default views

### Exit criteria

- A new developer can go from `pip install sqlmodel-ui` to a working dashboard in under 5 minutes
- `sqlmodel-ui doctor` passes on a clean integration
- Docs answer the first 10 questions any adopter would ask

---

## Cookbook

Patterns for common integration scenarios. Each recipe is self-contained and copy-pasteable.

---

### Recipe 1: Inventory Table with Inline Editing

**Scenario**: You have a parts inventory. You want a table where ops staff can edit quantities and status directly in cells.

```python
from sqlmodel_ui import register, mount, ViewSpec

class Part(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    sku: str = Field(index=True)
    name: str
    quantity: int
    location: str
    status: str = "in_stock"

register(Part, engine=engine, view=ViewSpec(
    readonly_fields=["id", "sku"],
    editable_fields=["quantity", "status", "location"],
    field_widgets={"status": "status_badge"},
    row_actions=["edit", "delete"],
))
mount(app)
```

**What you get**: A paginated table at `/ui/part` where `quantity`, `status`, and `location` cells are editable inline. Changes save on blur and sync to other browsers.

---

### Recipe 2: Live Monitoring Dashboard

**Scenario**: A `Metric` model receives inserts every few seconds from a collector. You want a live-updating chart.

```python
from sqlmodel_ui import register, mount, ViewSpec, ChartSpec, SyncMode

class Metric(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    host: str
    timestamp: datetime
    cpu: float
    memory: float

register(Metric, engine=engine, view=ViewSpec(
    default_view="chart",
    sync_mode=SyncMode.WEBSOCKET,
    charts=[
        ChartSpec(x="timestamp", y="cpu", kind="line", group_by="host"),
        ChartSpec(x="timestamp", y="memory", kind="line", group_by="host"),
    ],
))
mount(app)
```

**What you get**: A dashboard at `/ui/metric` with two live-updating line charts, one per metric, grouped by host. As the collector inserts rows, charts extend in real time.

---

### Recipe 3: Approval Workflow with Event Hooks

**Scenario**: A `ChangeRequest` model needs manager approval. When status changes to "approved", trigger a downstream deploy.

```python
from sqlmodel_ui import register, mount, ViewSpec, on_event, ConflictPolicy

class ChangeRequest(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    title: str
    description: str
    status: str = "pending"       # pending → approved → deployed
    requested_by: str
    approved_by: str | None = None

@on_event(ChangeRequest, "on_after_update")
def handle_approval(record: ChangeRequest, changes: dict):
    if changes.get("status") == "approved":
        trigger_deploy(record)

register(ChangeRequest, engine=engine, view=ViewSpec(
    field_order=["title", "status", "requested_by", "approved_by"],
    readonly_fields=["id", "requested_by"],
    field_widgets={"status": "status_badge"},
    conflict_policy=ConflictPolicy.REJECT_STALE,
))
mount(app)
```

**What you get**: A CRUD interface where changing `status` to "approved" fires `handle_approval`. `REJECT_STALE` prevents two managers from approving different versions simultaneously.

---

### Recipe 4: Multi-Model Fleet View with Relationships

**Scenario**: `Server` → `Service` → `Incident`. You want drill-down navigation from server to its services to their incidents.

```python
from sqlmodel_ui import register, mount, ViewSpec

class Server(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    hostname: str
    status: str = "active"
    services: list["Service"] = Relationship(back_populates="server")

class Service(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str
    port: int
    server_id: int = Field(foreign_key="server.id")
    server: Server = Relationship(back_populates="services")
    incidents: list["Incident"] = Relationship(back_populates="service")

class Incident(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    severity: str
    message: str
    resolved: bool = False
    service_id: int = Field(foreign_key="service.id")
    service: Service = Relationship(back_populates="incidents")

register(Server, engine=engine)
register(Service, engine=engine)
register(Incident, engine=engine, view=ViewSpec(
    field_widgets={"severity": "status_badge"},
))
mount(app)
```

**What you get**: Sidebar with Server, Service, Incident links. Clicking a server row shows its detail view with an inline service table. Clicking a service shows its incidents. Foreign key columns are clickable links.

---

### Recipe 5: Custom Kanban View via Plugin

**Scenario**: Your team prefers a kanban board for ticket management. You want to add a view type without modifying `sqlmodel-ui`.

```python
# In your codebase (or as a separate pip package)
from sqlmodel_ui.views.base import BaseView
import panel as pn

class KanbanView(BaseView):
    name = "kanban"

    def __init__(self, meta, group_field="status"):
        super().__init__(meta)
        self.group_field = group_field

    def render(self, data):
        groups = {}
        for row in data:
            groups.setdefault(row[self.group_field], []).append(row)
        return pn.Row(*[
            pn.Column(
                pn.pane.Markdown(f"### {status}"),
                *[pn.pane.HTML(self._card(r)) for r in rows]
            )
            for status, rows in groups.items()
        ])

    def _card(self, record):
        title = record.get("title", record.get("name", "—"))
        return f'<div class="kanban-card">{title}</div>'

# Register it
register(Ticket, engine=engine, view=ViewSpec(
    views=["table", KanbanView(group_field="priority")],
))
```

**What you get**: A view toggle at `/ui/ticket` — switch between standard table and kanban board. The kanban board groups tickets by `priority` and live-updates via the sync engine.

---

### Recipe 6: Bulk Operations Toolbar

**Scenario**: You need to update the status of 50 servers at once during a maintenance window.

```python
from sqlmodel_ui import register, mount, ViewSpec
from sqlmodel_ui.widgets.bulk_actions import BulkAction

register(Server, engine=engine, view=ViewSpec(
    bulk_actions=[
        BulkAction(
            label="Set Maintenance",
            mutation={"status": "maintenance"},
            confirm="Set {count} servers to maintenance mode?",
        ),
        BulkAction(
            label="Set Active",
            mutation={"status": "active"},
        ),
    ],
))
mount(app)
```

**What you get**: Checkbox column on the table. Select rows, click a bulk action button, confirm. All mutations go through the sync engine, so other browsers see the updates immediately.

---

### Recipe 7: External System Sync (Notify Pattern)

**Scenario**: An Ansible playbook updates server records directly via SQL. You want the dashboard to reflect those changes.

```python
# In your Ansible callback plugin or post-task hook:
import httpx

def on_playbook_complete(server_ids: list[int]):
    # Option A: HTTP notify endpoint
    httpx.post("http://localhost:8000/api/ui/server/notify", json={
        "ids": server_ids,
    })

# Or from Python directly:
from sqlmodel_ui import notify
notify(Server, server_ids)
```

**What you get**: After the playbook runs, all connected dashboards refresh the affected rows without a full page reload. No polling delay.

---

### Recipe 8: Field-Level Permissions

**Scenario**: Junior ops can view all fields but only edit `status`. Senior ops can edit everything.

```python
from sqlmodel_ui import register, mount, ViewSpec

def get_field_permissions(request) -> ViewSpec:
    """Called per-request. Return a ViewSpec based on the user's role."""
    if request.state.user.role == "junior":
        return ViewSpec(
            editable_fields=["status"],
            readonly_fields=["hostname", "ip_address", "id"],
        )
    return ViewSpec()  # defaults: all editable

register(Server, engine=engine, view=get_field_permissions)
mount(app)
```

**What you get**: `ViewSpec` as a callable. `sqlmodel-ui` calls it with the current request, so permissions resolve dynamically per user. Junior ops see greyed-out fields; senior ops get full edit access.

---

### Recipe 9: Composing a Dashboard from Multiple Models

**Scenario**: An ops overview page that shows server health, recent incidents, and deployment status side by side.

```python
from sqlmodel_ui import register, mount, DashboardSpec, ViewRef, ChartSpec

register(Server, engine=engine)
register(Incident, engine=engine)
register(Deployment, engine=engine)

mount(app, dashboards=[
    DashboardSpec(
        name="ops-overview",
        path="/ui/dashboard/ops",
        layout=[
            [ViewRef(Server, view="chart", chart=ChartSpec(x="status", kind="bar"))],
            [ViewRef(Incident, view="table", filters={"resolved": False}),
             ViewRef(Deployment, view="table", limit=10)],
        ],
    ),
])
```

**What you get**: A custom dashboard at `/ui/dashboard/ops` with a server status bar chart on top, and side-by-side tables of open incidents and recent deployments below. All panels live-update.

---

## Integration Cheatsheet

**I already have a FastAPI + SQLModel app. What do I do?**

```bash
pip install sqlmodel-ui
```

```python
# In your existing main.py, add 3 lines:
from sqlmodel_ui import register, mount

register(YourModel, engine=your_engine)  # repeat per model
mount(app)                                # app is your FastAPI instance
```

**I want to customize what fields show up.**

```python
from sqlmodel_ui import register, mount, ViewSpec

register(YourModel, engine=your_engine, view=ViewSpec(
    hidden_fields=["password_hash"],
    readonly_fields=["id", "created_at"],
))
mount(app)
```

**I want live-updating charts.**

```python
from sqlmodel_ui import register, mount, ViewSpec, ChartSpec, SyncMode

register(Metric, engine=engine, view=ViewSpec(
    sync_mode=SyncMode.WEBSOCKET,
    charts=[ChartSpec(x="timestamp", y="value", kind="line")]
))
mount(app)
```

**I want to react to data changes from any source.**

```python
from sqlmodel_ui import on_event

@on_event(YourModel, "on_after_update")
def my_handler(record, changes):
    print(f"Changed: {changes}")
```

**I want to control where the UI lives.**

```python
mount(app, prefix="/admin/ui")  # default is /ui
```

**I want to add a custom view type.**

```python
from sqlmodel_ui.views.base import BaseView

class MyView(BaseView):
    name = "my_view"
    def render(self, data): ...

register(Model, engine=engine, view=ViewSpec(views=["table", MyView()]))
```

---

## Design Principles

- **Zero config by default, full control when needed.** `register()` + `mount()` should just work. `ViewSpec` exists for when "just works" isn't enough.
- **Non-invasive.** `sqlmodel-ui` never modifies your models, your database, or your existing routes. It only reads model metadata and adds its own routes.
- **Two-way by default.** Data flows from DB → UI and from UI → DB. External writes propagate. The sync engine is always on; you choose the transport (WebSocket or poll).
- **Your auth, your rules.** `sqlmodel-ui` routes are standard FastAPI routes. Your existing middleware (auth, CORS, rate limiting) applies automatically.
- **Same extension points, inside and out.** Every built-in view uses the same `BaseView` contract available to plugins. Nothing is privileged.

---

## Current Implementation Status

| Phase | Title | Status | Tests |
| ----- | ----- | ------ | ----- |
| 1 | Foundation (bridge, registry, table, REST) | Complete | |
| 2 | CRUD & Forms (form view, detail view, ViewSpec) | Complete | |
| 3 | Two-Way Sync (WebSocket, DataStream, EventBus) | Complete | |
| 4 | Multi-Model & Relationships (nav, FK links, filters) | Complete | |
| 5 | Visualization & Charts (ChartView, CompositeView, search, server-side REST filters) | Complete | |
| 6 | Modularity & Plugin System | Complete | 144 passing |
| 7 | Hardening & DX | Partial | |
| 8 | Enhanced Charts & Panel Visualizations | Partial | 185 passing |

### Phase 6 — What was implemented

- `register_view(cls)` — register a `BaseView` subclass by name into the view registry
- `register_widget(name)` — decorator that maps a name string to a field-level renderer callable
- `register_hook(event, fn)` / `fire_hook(event, **kw)` — framework lifecycle hooks (`on_mount`, `on_register`, `on_request`, `on_render`)
- `PluginSpec(name, views, widgets, hooks)` — bundles a plugin's components; `widgets` is a list of `(name, fn)` tuples; `hooks` supports `"event_name"` (lifecycle) and `"model_name.event_name"` (data hooks)
- `load_plugin(spec)` — applies a `PluginSpec`: registers views, named widgets, lifecycle hooks, and deferred model data hooks
- `discover_plugins()` — auto-discovers installed packages via `sqlmodel_ui.plugins` entry points (called automatically on `mount()`)
- `mount(app, plugins=[...])` — explicit plugin loading (still supported alongside auto-discovery)
- `on_register` fires from `registry.add()` for every model registration
- `on_mount` fires at the end of `mount()`
- Deferred model hooks: plugins registered before `register()` are flushed when the model registers
- Public API extended: `from sqlmodel_ui import register_view, register_widget, register_hook, PluginSpec`
- `examples/plugin_example/main.py` — shows `KanbanView` (custom `BaseView`), `priority_badge` widget, `PluginSpec` with lifecycle + data hooks

### Phase 8 — What was implemented

- `ChartSpec` extended with: `stacked`, `streaming_mode`, `date_range_filter`, `category_filter`, `figure_factory`
- **Datetime x-axis**: `_is_datetime_col()` detects datetime fields; `_coerce_datetime_col()` converts to `pd.Timestamp`; `DatetimeTickFormatter` auto-applied; HoverTool uses `"datetime"` formatter
- **HoverTool**: auto-added to every Bokeh figure with `@x{%F %H:%M}` for datetime, `@y{0,0.00}` for numeric, `mode="vline"` for time-series
- **New chart kinds**: `"area"` (varea + line), `"step"` (step with `mode="before"`), `"hbar"` (horizontal bar with swapped axes)
- **Stacked bar**: `ChartSpec(stacked=True, kind="bar", group_by=...)` pivots the dataframe and renders `vbar_stack` with per-group legend
- **`figure_factory`**: `ChartSpec.figure_factory=callable(df)→bokeh.Figure` — factory called with prepared/aggregated dataframe; result wrapped in `pn.pane.Bokeh`
- **`date_range_filter=True`**: wraps chart in `pn.Column` with `pn.widgets.DateRangePicker`; chart reactively re-renders via `pn.bind()` when range changes
- **`category_filter="field"`**: wraps chart in `pn.Column` with `pn.widgets.MultiChoice` populated from field unique values; chart filters series on change
- Combined filters (both `date_range_filter` and `category_filter` on same spec) supported
- `_unique_ordered()` helper for deduplicated categorical x-ranges
- Full backward compatibility: all Phase 5 `ChartSpec` usage unchanged

### Phase 8 — Remaining (from plan)

- [ ] Live-streaming: `on_mutation()` appends new rows to `ColumnDataSource` without full rebuild (requires stored CDS reference + Panel callback wiring)
- [ ] Export toolbar: "Download CSV" button above each chart; Bokeh `SaveTool` for PNG
- [ ] Linked chart interactions: `ChartSpec.link_to` shared brush selection via CDSView
- [ ] hvPlot integration: `ChartSpec.backend="hvplot"` optional higher-level backend

### Phase 7 progress

- [x] `sqlmodel-ui doctor` — dependency check, model validation, hooks, sync streams
- [x] Click CLI with four subcommands: `doctor`, `serve`, `cookbook`, `test`
- [x] `sqlmodel-ui cookbook` — built-in explorer (`sqlmodel_ui._examples.cookbook`) with 5 demo models, auto-seed, composite dashboard, splash page at `/`
- [x] Docs: quickstart, architecture, viewspec-reference, rest-api, events-reference, cookbook (10 recipes)
- [ ] Error messages that teach (structured `ItUiError` with fix suggestions)
- [ ] `sqlmodel-ui doctor` WebSocket connectivity test
- [ ] Plugin compatibility validation in doctor

---

## Phase 8 — Enhanced Charts & Panel Visualizations

**Goal**: Upgrade `ChartView` from a static Bokeh renderer to a production-quality interactive
visualization layer, and add Panel-native widget-driven chart interactions.

### Motivation

Phase 5 delivered functional Bokeh charts (line, bar, scatter) via `panel.pane.Bokeh`.
Phase 8 makes them interactive, live-streaming, and extensible — covering the full
"paneljs graphs" pattern including linked charts, hover tooltips, date-range filtering,
and incremental data push.

### Phase 8 Steps

1. **Live-streaming chart updates**
   - `ChartView.on_mutation()` currently a no-op — make it append new data points to a
     `ColumnDataSource` without a full rebuild
   - Add `streaming_mode: bool` to `ChartSpec` (default `False`; set `True` for append-only metrics)
   - Cap stream length with `rollover` parameter to bound memory on long-running charts

2. **HoverTool with formatted tooltips**
   - Auto-add `HoverTool` to every Bokeh figure
   - Format: `[(x_label, "@x{%F %H:%M}"), (y_label, "@y{0.2f}")]` with `formatters`
   - Datetime columns detected from `ModelMeta` field types and use `DatetimeTickFormatter`

3. **Datetime x-axis handling**
   - Detect `datetime` columns from `ModelMeta` and coerce `plot_df[spec.x]` to
     `pd.to_datetime()` before passing to Bokeh
   - Apply `DatetimeTickFormatter` with sensible defaults (hours vs days vs months)
   - Ensure timezone-naive datetimes don't cause rendering errors

4. **Additional chart kinds**
   - `"area"` — filled area chart (single series or stacked)
   - `"step"` — step line (useful for discrete state transitions)
   - `"hbar"` — horizontal bar (for ranking / leaderboard views)
   - Extend `ChartSpec.kind` type hint to include these values

5. **Stacked and grouped bar charts**
   - Add `ChartSpec.stacked: bool = False`
   - When `stacked=True` + `group_by` set, render a stacked `vbar_stack` instead of
     side-by-side dodged bars

6. **Linked chart interactions**
   - `ChartSpec.link_to: str | None` — link two charts by the same `group` name so that
     box-select / lasso-select on one highlights the same points in the other
   - Implemented via Bokeh `CDSView` + shared `ColumnDataSource`

7. **Chart-level filter widgets**
   - `ChartSpec.date_range_filter: bool = False` — renders a Panel `DateRangePicker` above
     the chart; the chart's `ColumnDataSource` is filtered client-side on change
   - `ChartSpec.category_filter: str | None` — renders a `MultiChoice` widget to show/hide
     series by `group_by` value

8. **Custom Bokeh figure passthrough**
   - `ChartSpec.figure_factory: Callable[[pd.DataFrame], bokeh.Figure] | None`
   - When set, the factory is called with the (optionally aggregated) dataframe and should
     return a fully configured Bokeh figure; `sqlmodel-ui` wraps it in `panel.pane.Bokeh` only
   - Gives power users full Bokeh control without subclassing `ChartView`

9. **Export toolbar**
   - Add a "Download CSV" button above each chart (exports the chart's underlying dataframe)
   - Leverage Bokeh's built-in `SaveTool` for PNG export from the toolbar

10. **hvPlot integration (optional / behind flag)**
    - `ChartSpec.backend: "bokeh" | "hvplot" = "bokeh"`
    - When `backend="hvplot"`, use `hvplot.pandas` for higher-level declarative charts
    - hvPlot handles datetime axes, legends, and linked selections automatically

### Phase 8 Exit Criteria

- A `ChartSpec(x="recorded_at", y="value", kind="line", streaming_mode=True)` chart
  appends new points within 100ms of a WebSocket patch arriving
- HoverTool shows formatted datetime and numeric values on hover for all chart kinds
- `kind="area"` and `kind="step"` render correctly
- `ChartSpec.date_range_filter=True` renders a date picker that filters the chart in-place
- `ChartSpec.figure_factory=my_fn` renders the returned Bokeh figure without error

---

### Key API Decisions Locked In

- `register(Model, engine=engine, view=ViewSpec(...))` — keyword is `view=`, not `view_spec=`
- `mount(app, extra_apps={"/ui/dashboard": factory})` — composite dashboards via `extra_apps`
- `BulkAction` imported from `sqlmodel_ui.widgets.bulk_actions`, not `sqlmodel_ui.viewspec`
- `on_event` is the decorator (not `events.on`)
- `build_composite_app(rows, title)` returns a Panel app factory; mount via `extra_apps`
- `ConflictPolicy.REJECT_STALE` requires `updated_at: datetime` field on the model
- `sqlmodel_ui._examples.cookbook.main:app` is the installed cookbook module for `sqlmodel-ui cookbook`
- `PluginSpec.widgets` is `list[tuple[str, Callable]]` — named pairs, not bare functions
- `PluginSpec.hooks` format: `{"event"}` for lifecycle, `{"model.event"}` for data hooks
- `from sqlmodel_ui import register_view, register_widget, register_hook, PluginSpec`
- **Teach, don't gatekeep.** Error messages include fix suggestions. Docs assume you're busy and need answers fast.
