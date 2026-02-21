# Architecture Overview

sqlmodel-ui is a thin integration layer that attaches a live-updating admin UI and
data API to any FastAPI + SQLModel application. It introduces no new
persistence layer and no required changes to existing model definitions.

---

## Component map

```
Consumer application
 │
 ├─ models.py          ← Your SQLModel models (unchanged)
 │
 └─ main.py
     ├─ register(MyModel, engine=engine, view=ViewSpec(...))
     │   └─ registry.add()  ──→  Registry  (singleton dict, model_name → Registration)
     │
     └─ mount(app)
         ├─ build_api_router()   ──→  FastAPI: /api/ui/*   (REST + server-side field filters)
         ├─ build_ws_router()    ──→  FastAPI: /ws/ui/*   (bidirectional sync)
         └─ mount_panel_apps()   ──→  Panel:   /ui/*      (CRUD SPA, charts, search)
```

---

## Core modules

| Module | Responsibility |
|--------|---------------|
| `__init__.py` | Public API: `register()`, `mount()`, `on_event()`, `notify()` |
| `registry.py` | Singleton model store. Maps `model_name → Registration(model_class, engine, meta, view_spec)` |
| `bridge.py` | SQLModel introspection. Produces `ModelMeta` + `FieldMeta` from any SQLModel table class |
| `viewspec.py` | Configuration dataclasses: `ViewSpec`, `SyncMode`, `ConflictPolicy`, `ChartSpec`, etc. |
| `router.py` | FastAPI route generation. REST endpoints with server-side field filters + WebSocket sync endpoint |
| `panel_app.py` | Panel app factory. SPA-style CRUD UI with search bar, filter bar, bulk actions per model |
| `sync.py` | Two-way sync engine: `DataStream` (snapshot/diff/broadcast) + `Mutation.apply()` + `ConflictError` |
| `events.py` | EventBus: `on_event()` decorator, `fire()`, `notify()`, `drain_notifications()` |
| `layout.py` | `build_nav_sidebar()`, `build_breadcrumb()`, `build_page_header()` |
| `views/` | Pluggable view classes: `TableView`, `FormView`, `DetailView`, `ChartView`, `CompositeView` |
| `widgets/` | Reusable Panel widgets: `BulkAction` toolbar, filter bar, search bar, status badge |
| `cli.py` | `sqlmodel-ui doctor` validation command |

---

## Request flows

### REST read with field filters (`GET /api/ui/server?status=active`)

```
GET /api/ui/server?status=active&environment=production&page=1
 │
 └─ router.list_records()
     ├─ registry.get("server")         → Registration
     ├─ Resolve ViewSpec (or factory)
     ├─ Parse extra query params        {"status": "active", "environment": "production"}
     ├─ Build WHERE clauses:
     │   str fields  →  col.ilike("%active%")   (case-insensitive substring)
     │   bool fields →  col == True/False
     │   numeric     →  col == coerced_val
     ├─ session.exec(stmt).all()
     ├─ Strip hidden_fields
     └─ Paginate + return JSON
```

### REST write (`PUT /api/ui/server/1`)

```
HTTP PUT /api/ui/server/1  {"status": "maintenance"}
 │
 └─ router.update_record()
     ├─ registry.get("server")         → Registration
     ├─ strip readonly_fields
     ├─ _check_conflict()              (REJECT_STALE policy)
     ├─ Session.get(Server, 1)
     ├─ setattr(record, "status", "maintenance")
     ├─ session.commit()
     └─ _fire_event(Server, "on_after_update", record, {"status": "maintenance"})
         └─ events.fire()              → calls registered @on_event handlers
```

### WebSocket mutation (`{"op": "update", "id": 1, "changes": {...}}`)

```
WS message received
 │
 └─ build_ws_router.ws_endpoint()
     ├─ json.loads(raw)
     ├─ Mutation("update", 1, {"status": "maintenance"})
     └─ stream.apply_and_broadcast(mutation, view_spec)
         ├─ mutation.apply(Server, engine, view_spec)
         │   ├─ strip readonly_fields
         │   ├─ session.get(Server, 1)
         │   ├─ setattr + session.commit()
         │   └─ return record
         ├─ _take_snapshot()           → full SELECT *
         ├─ _compute_diff(new_snap)    → [{"op":"update","id":1,"changes":{...}}]
         ├─ _snapshot = new_snap
         └─ broadcast_patch(patch)     → ws.send_text() to all connected clients
```

### Poll loop (background, every `sync_interval` seconds)

```
DataStream.poll_loop()  [asyncio.Task, started on first WS connection]
 │
 └─ loop every sync_interval:
     ├─ events.drain_notifications("server")   ← clears notify() queue
     ├─ _take_snapshot()
     ├─ _compute_diff(new_snap)
     ├─ _snapshot = new_snap
     └─ if patches: broadcast_patch(...)       → all connected WS clients
```

### Panel page load (`GET /ui/server`)

```
Browser opens http://localhost:8000/ui/server
 │
 └─ Panel serves the FastListTemplate
     └─ make_panel_app("server")()   [called per connection]
         ├─ registry.get("server")
         ├─ fetch_data()              → SELECT * with hidden_fields filtered
         ├─ build_search_widget()     → TextInput wired to Tabulator.value
         ├─ build_filter_bar()        → Select/RangeSlider wired to Tabulator.value
         ├─ build_bulk_toolbar()      → bulk action buttons (if configured)
         ├─ TableView.render(data)    → pn.widgets.Tabulator
         ├─ show_table()              ← initial view
         └─ content = pn.Column(...)  ← reactive — swapped on navigation
```

---

## Data flow diagram

```
Browser
  │
  ├──── HTTP GET /api/ui/server?status=active ────────────────────►  REST Router
  │                                                                    │ WHERE ilike
  │◄─── JSON {total, page, data: [...]} ────────────────────────────  │
  │                                                                    │
  ├──── WS  ws://…/ws/ui/server ──────────────────────────────────►  WS Router
  │◄─── {"type":"snapshot","data":[...]}  ─────────────────────────  │
  │                                              ┌──── DataStream ────┤
  │◄─── {"type":"patch","patches":[...]}  ←──────┤  (poll loop)      │
  │                                              └──── SELECT * ──────┘
  │                                                         │
  ├──── WS {"op":"update","id":1,...} ─────────────────►  │
  │◄─── {"type":"patch","patches":[...]}  ─────────────────┤
  │                                                         │
  ├──── HTTP GET /ui/server ───────────────────────────► Panel App
  │◄─── HTML + Bokeh WebSocket ─────────────────────────   │
  │                                    search + filter + Tabulator + Charts
```

---

## Registry

`registry.py` holds a single module-level dict `_registry: dict[str, Registration]`.

```python
@dataclass
class Registration:
    model_class: type       # Server, Incident, etc.
    engine: Engine          # SQLAlchemy engine
    meta: ModelMeta         # introspected field metadata
    view_spec: ViewSpec     # display/edit config
    view_spec_factory: Callable | None  # dynamic per-request ViewSpec
```

`register()` calls `bridge.build_model_meta(model_class)` to produce
`ModelMeta` and stores everything in the registry. `mount()` reads the
registry to know which routes and Panel apps to create.

---

## ModelMeta and FieldMeta

`bridge.py` introspects SQLModel table classes without requiring a database
connection:

```python
@dataclass
class ModelMeta:
    model_class: type
    model_name: str         # lower-cased class name
    table_name: str         # DB table name (__tablename__)
    fields: list[FieldMeta]
    primary_key_field: str

@dataclass
class FieldMeta:
    name: str
    python_type: type       # str, int, float, bool, datetime, date, …
    nullable: bool
    default: Any
    primary_key: bool
    foreign_key: str | None # e.g. "server.id"
    description: str | None
    index: bool
    unique: bool
```

Views use `FieldMeta.python_type` to select the correct Panel widget or
Tabulator editor. FK fields are rendered as clickable links in `DetailView`.

---

## View system

Views are independent Python classes under `views/`:

```
views/
  base.py       — BaseView ABC: render(data) → pn.Viewable
  table.py      — TableView: Tabulator with pagination, inline edit, header filters
  form.py       — FormView: per-field Panel widgets, create + edit modes
  detail.py     — DetailView: read-only display, FK links, action buttons
  chart.py      — ChartView: Bokeh line/bar/scatter per ChartSpec, group_by/aggregate
  composite.py  — CompositeView: FlexBox grid of child views; build_composite_app()
```

Each view is instantiated fresh per Panel session (per browser tab), so state
is isolated. Views do not communicate with each other directly — `panel_app.py`
orchestrates all navigation by swapping `content.objects`.

### ChartView

Renders one Bokeh figure per `ChartSpec` in `ViewSpec.charts`. If no specs
are configured, it auto-detects two numeric columns and plots a line chart:

```python
ViewSpec(charts=[
    ChartSpec(x="recorded_at", y="value", kind="line",
              group_by="name", aggregate="mean", title="Avg by metric"),
    ChartSpec(x="server_id",   y="value", kind="bar",
              aggregate="sum", title="Total by server"),
])
```

### CompositeView / build_composite_app

Arranges multiple child views in a responsive `pn.FlexBox` grid. Each cell
is a `pn.Card`. Use `build_composite_app()` to register a standalone
dashboard page:

```python
from sqlmodel_ui.views.composite import build_composite_app
from sqlmodel_ui.viewspec import ViewRef

dashboard_factory = build_composite_app(
    rows=[
        [ViewRef(Server, view="table"), ViewRef(Incident, view="table")],
        [ViewRef(Metric, view="chart")],
    ],
    title="Ops Dashboard",
)
# Register with Panel/FastAPI:
# add_applications({"/ui/dashboard": dashboard_factory}, app)
```

---

## Sync engine

`sync.py` provides two classes:

**`DataStream`** — one instance per registered model, shared across all
WebSocket sessions for that model:

```
_streams: dict[str, DataStream]   # model_name → stream
```

```
DataStream
 ├─ _clients: set[WebSocket]     — connected browser sockets
 ├─ _snapshot: dict[pk, dict]    — last full snapshot {pk: {field: value}}
 └─ _poll_task: asyncio.Task     — started on first connection, cancelled when empty
```

**`Mutation`** — a single structured write, applied in one SQLModel session.
Readonly fields are stripped before write.

---

## EventBus

`events.py` maintains a `model_class → event_name → [handler]` dict.
All six events fire from three write paths:

| Write path | Hooks fired |
|-----------|-------------|
| REST POST | `on_after_create` |
| REST PUT  | `on_after_update` |
| REST DELETE | `on_before_delete`, `on_after_delete` |
| WS mutation | `on_after_{op}` |
| Panel form submit | `on_before_{op}`, `on_after_{op}` |

`on_before_*` hooks can abort writes by raising. `on_after_*` hooks are
wrapped in try/except to prevent one bad hook from breaking others.

---

## Adding a custom widget

Register a Panel widget class against a string name, then reference it in
`ViewSpec.field_widgets`:

```python
from sqlmodel_ui.widgets import register_widget
import panel as pn

@register_widget("color_picker")
class ColorPickerWrapper:
    def build(self, field_meta, value, readonly):
        if readonly:
            return pn.widgets.StaticText(name=field_meta.name, value=str(value))
        return pn.widgets.ColorPicker(name=field_meta.name, value=value or "#ffffff")
```

```python
register(Theme, engine=engine, view=ViewSpec(
    field_widgets={"hex_color": "color_picker"}
))
```

---

## Extension points

| Feature | Entry point |
|---------|-------------|
| Custom views | Subclass `BaseView`, set `name` attribute, register via `views/__init__.py` |
| Custom widgets | `@register_widget("name")` in `widgets/__init__.py` |
| Plugins | `PluginSpec` in `plugins/` — registers views, widgets, event hooks |
| Composite dashboards | `build_composite_app(rows, title)` + `ViewRef` objects |
| Dynamic ViewSpec | Pass a `Callable[[Request], ViewSpec]` to `register()` |
| Server-side auth | Callable ViewSpec factory that inspects `request.headers` / `request.user` |

---

## See also

- [Quickstart](quickstart.md)
- [ViewSpec reference](viewspec-reference.md)
- [Events reference](events-reference.md)
- [Two-way sync engine](two-way-sync.md)
- [REST API reference](rest-api.md)
- [Cookbook](cookbook.md)
