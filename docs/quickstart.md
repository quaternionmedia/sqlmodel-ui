# Quickstart

Get a live CRUD admin panel with two-way data sync running in under five minutes.

---

## Prerequisites

- Python 3.11+
- A FastAPI + SQLModel project (or start fresh below)
- `uv` or `pip` for package management

## 1. Install

```bash
pip install sqlmodel-ui
# or
uv add sqlmodel-ui
```

## 2. Define your model

Use any existing SQLModel table model — no changes required.

```python
# models.py
from sqlmodel import Field, SQLModel

class Server(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    hostname: str
    ip_address: str
    status: str = "active"
```

## 3. Register and mount

```python
# main.py
from fastapi import FastAPI
from sqlmodel import create_engine, SQLModel

from sqlmodel_ui import mount, register
from models import Server

engine = create_engine("sqlite:///servers.db")
SQLModel.metadata.create_all(engine)

app = FastAPI()

register(Server, engine=engine)
mount(app)
```

That's the entire integration. `register()` records the model and engine;
`mount()` adds all Panel apps and the WebSocket sync router to your FastAPI app.

## 4. Run

```bash
uvicorn main:app --reload
```

Open your browser:

| URL | Description |
|-----|-------------|
| `http://localhost:8000/ui/server` | Admin table view with live sync |
| `http://localhost:8000/api/ui/server` | JSON REST endpoint |
| `ws://localhost:8000/ws/ui/server` | WebSocket sync stream |

## 5. What you get

- **Table view** — paginated, sortable, inline-editable grid
- **Detail view** — single-record page with FK navigation links
- **Create / Edit forms** — per-field Panel widgets auto-selected by Python type
- **Delete** — inline confirmation dialog
- **REST endpoint** — `GET /api/ui/{model}` returns JSON list
- **WebSocket sync** — `ws://…/ws/ui/{model}` streams `snapshot` + `patch` messages

---

## Adding a second model

Call `register()` once per model before `mount()`:

```python
register(Server,  engine=engine)
register(Service, engine=engine)
mount(app)
```

Each model gets its own Panel app and WebSocket route. A navigation sidebar
links all registered models automatically.

---

## Customising the view

Pass a `ViewSpec` to `register()` to control field visibility, ordering,
read-only rules, and bulk actions without touching sqlmodel-ui internals:

```python
from sqlmodel_ui.viewspec import ViewSpec
from sqlmodel_ui.widgets.bulk_actions import BulkAction

server_spec = ViewSpec(
    hidden_fields=["checksum_md5"],
    readonly_fields=["id", "commissioned_on"],
    field_order=["hostname", "ip_address", "status", "environment"],
    bulk_actions=[
        BulkAction(
            label="Set Maintenance",
            mutation={"status": "maintenance"},
            confirm="{count} server(s) placed in maintenance.",
        ),
    ],
    page_size=25,
)

register(Server, engine=engine, view=server_spec)
```

See [viewspec-reference.md](viewspec-reference.md) for the full API.

---

## Reacting to changes with events

Register callbacks that fire before or after each write operation:

```python
from sqlmodel_ui import on_event, notify

@on_event(Server, "on_after_create")
def alert_new_server(record, changes):
    print(f"New server: {record.hostname}")
    # Push an immediate WS update to all connected browsers:
    notify(Server, record.id)

@on_event(Server, "on_before_delete")
def guard_delete(record, changes):
    if record.status == "active":
        raise ValueError("Cannot delete an active server.")
```

Available hooks: `on_before_create`, `on_after_create`, `on_before_update`,
`on_after_update`, `on_before_delete`, `on_after_delete`.

See [events-reference.md](events-reference.md) for the full event API.

---

## Search bar

A full-text search input is rendered above the filter bar automatically.
It matches any row where **any visible string column** contains the query
(case-insensitive, substring). A **Clear** button resets to the full table.

No configuration required — it appears whenever the model has at least one
string field.

---

## Filter bar

A filter bar is automatically rendered above each table when the model has
filterable fields (string, bool, int/float). No configuration required:

- **String fields** with ≤ 20 unique values — dropdown
- **String fields** with many values — text search (substring, case-insensitive)
- **Bool fields** — Any / Yes / No dropdown
- **Numeric fields** — range slider

The **Reset** button restores all filters and reloads fresh data.

---

## Charts

Add `ChartSpec` objects to `ViewSpec.charts` to render Bokeh charts below
the table. Charts use fields already on your model — no extra setup needed:

```python
from sqlmodel_ui.viewspec import ChartSpec, ViewSpec

register(Metric, engine=engine, view=ViewSpec(
    charts=[
        ChartSpec(
            x="recorded_at",
            y="value",
            kind="line",
            group_by="name",
            aggregate="mean",
            title="Average value over time",
        ),
    ]
))
```

Supported `kind` values: `"line"`, `"bar"`, `"scatter"`.

When no `charts` are configured, `ChartView` auto-detects two numeric
columns and renders a line chart.

---

## Composite dashboards

Show multiple models side-by-side on a single page using
`build_composite_app()` and the `extra_apps` argument to `mount()`:

```python
from sqlmodel_ui import mount, register
from sqlmodel_ui.views.composite import build_composite_app
from sqlmodel_ui.viewspec import ViewRef

register(Server, engine=engine)
register(Metric, engine=engine)

dashboard = build_composite_app(
    rows=[
        [ViewRef(Server, view="table"), ViewRef(Incident, view="table")],
        [ViewRef(Metric, view="chart")],
    ],
    title="Ops Dashboard",
)

mount(app, extra_apps={"/ui/dashboard": dashboard})
```

Each `ViewRef` cell is a titled card. Rows wrap responsively.
Pass `filters={"status": "active"}` or `limit=10` to `ViewRef` to
pre-filter or cap data in a specific cell.

---

## Server-side REST filtering

Append field names as query parameters to filter records at the database
level — useful for large tables or API clients:

```bash
# Active production servers
curl "http://localhost:8000/api/ui/server?status=active&environment=production"

# Assets whose title contains "promo"
curl "http://localhost:8000/api/ui/mediaasset?title=promo"

# In-stock products, second page
curl "http://localhost:8000/api/ui/product?in_stock=true&page=2"
```

String fields use `LIKE %val%` (case-insensitive). Bool fields accept
`true`/`false`. Unknown field names are silently ignored.

See [REST API reference](rest-api.md) for the full query parameter reference.

---

## CLI reference

sqlmodel-ui ships a Click-based CLI with four subcommands:

```bash
sqlmodel-ui --help             # list all subcommands
sqlmodel-ui doctor [-v]        # health check (deps, models, hooks, sync streams)
sqlmodel-ui serve APP          # serve any FastAPI app via uvicorn
sqlmodel-ui cookbook           # launch the built-in cookbook explorer
sqlmodel-ui test [PATH] [-v]   # run pytest
```

### `sqlmodel-ui doctor`

Validates dependencies, registered models, event hooks, and active sync
streams:

```bash
sqlmodel-ui doctor          # basic check
sqlmodel-ui doctor -v       # verbose: field lists, hook registrations, sync state
```

Example output:

```text
sqlmodel-ui doctor
==================================================

Dependencies
------------------------------
  [ok  ] panel  1.8.7
  [ok  ] fastapi  0.129.0
  [ok  ] click  8.3.1
  ...

Registered models
------------------------------
  [ok  ] Server  pk=id  table=server  fields=13
  [ok  ] Incident  pk=id  table=incident  fields=11

Event hooks
------------------------------
  [ok  ] Server.on_after_create  ->  alert_new_server
  2 hook(s) registered.
```

### `sqlmodel-ui serve`

Launches any FastAPI app with uvicorn. Convenience wrapper around
`uvicorn APP --host HOST --port PORT [--reload]`:

```bash
sqlmodel-ui serve myapp.main:app
sqlmodel-ui serve myapp.main:app --port 9000 --reload
sqlmodel-ui serve myapp.main:app --host 0.0.0.0
```

### `sqlmodel-ui cookbook`

Starts the built-in cookbook example explorer — five demo models, charts,
bulk actions, event hooks, and a composite ops dashboard:

```bash
sqlmodel-ui cookbook                 # http://127.0.0.1:8000/ui/dashboard
sqlmodel-ui cookbook --port 9000     # custom port
```

### `sqlmodel-ui test`

Runs pytest over the sqlmodel-ui test suite (or any path you specify):

```bash
sqlmodel-ui test                     # tests/ directory
sqlmodel-ui test tests/test_phase5.py -v
sqlmodel-ui test -k "filter"         # run only tests matching "filter"
```

---

## Runnable examples

### Cookbook explorer (recommended starting point)

Five demo models (Incident, Deployment, Metric, ConfigEntry, AuditLog) with
charts, bulk actions, conflict detection, event hooks, and a composite
ops dashboard — all auto-seeded with realistic data:

```bash
sqlmodel-ui cookbook                 # starts on http://127.0.0.1:8000
```

Source: [`examples/cookbook/`](../examples/cookbook/) or the installed
`sqlmodel_ui._examples.cookbook.main` module.

### Media + devops demo

A full demo with ten models, ViewSpec configurations, bulk actions, and event
hooks is in [`examples/media_devops/`](../examples/media_devops/).

```bash
sqlmodel-ui serve examples.media_devops.main:app --reload
# or
cd examples/media_devops && uvicorn main:app --reload
```

---

## Troubleshooting

### `AttributeError: module 'sqlmodel_ui.events' has no attribute 'on'`

The decorator is `on_event`, not `on`. Use:

```python
from sqlmodel_ui import on_event           # top-level (preferred)
# or
from sqlmodel_ui import events
@events.on_event(MyModel, "...")     # sub-module form
```

### `TypeError: register() got an unexpected keyword argument 'view_spec'`

The keyword argument is `view=`, not `view_spec=`:

```python
register(MyModel, engine=engine, view=my_spec)  # correct
```

### `BulkAction` import error

`BulkAction` is in the widgets module, not viewspec:

```python
from sqlmodel_ui.widgets.bulk_actions import BulkAction   # correct
```

### WebSocket table shows "no such table"

When using SQLite in-memory databases in tests, pass `StaticPool` so the
same connection is used across threads:

```python
from sqlalchemy.pool import StaticPool
engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
```

### `PydanticUndefinedType` error on FK fields

This is a known SQLModel/Pydantic v2 interaction — sqlmodel-ui handles it internally
since v0.1. Run `sqlmodel-ui doctor` to confirm you are on a supported version.

---

## Next steps

- [Cookbook](cookbook.md) — ready-to-deploy end-to-end patterns
- [ViewSpec reference](viewspec-reference.md) — all configuration options
- [Events reference](events-reference.md) — lifecycle hook API
- [Two-way sync engine](two-way-sync.md) — WebSocket sync protocol
- [REST API reference](rest-api.md) — JSON endpoints, server-side filters
- [Architecture overview](architecture.md) — component map and data flow
