# ViewSpec Reference

`ViewSpec` is the primary configuration object for customising how a registered
model is displayed and edited. Pass it as the `view` keyword argument to
`register()`:

```python
from sqlmodel_ui import register
from sqlmodel_ui.viewspec import ViewSpec

register(MyModel, engine=engine, view=ViewSpec(...))
```

All fields are optional — `ViewSpec()` with no arguments is valid and produces
a sensible default layout.

---

## Field reference

### `hidden_fields`

**Type:** `list[str]` | **Default:** `[]`

Field names that should not appear in any view (table, form, or detail).
Useful for internal fields like checksums, raw blobs, or computed columns you
manage separately.

```python
ViewSpec(hidden_fields=["checksum_md5", "raw_payload"])
```

---

### `readonly_fields`

**Type:** `list[str]` | **Default:** `[]`

Fields shown in views but not editable by the user. Rendered as `StaticText`
in forms and disabled cells in the table.

Mutations sent via WebSocket also respect this list — values for read-only
fields are silently stripped before the database write.

```python
ViewSpec(readonly_fields=["id", "created_at", "uploaded_by"])
```

---

### `editable_fields`

**Type:** `list[str]` | **Default:** `[]` (meaning *all non-PK fields*)

When non-empty, **only** these fields are editable. All other non-PK fields
become read-only. Takes precedence over `readonly_fields` when both are set.

```python
ViewSpec(editable_fields=["status", "notes"])  # only these two are writable
```

---

### `field_order`

**Type:** `list[str]` | **Default:** `[]` (model definition order)

Controls the left-to-right (table) or top-to-bottom (form/detail) field order.
Fields not listed appear after the listed ones in their original order.

```python
ViewSpec(field_order=["hostname", "ip_address", "status", "id"])
```

---

### `field_widgets`

**Type:** `dict[str, str]` | **Default:** `{}`

Override the default Panel widget for a specific field. Maps a field name to a
registered widget name string.

> Currently reserved for future custom widget registration.  The default
> auto-selection (str → TextInput, int → IntInput, bool → Checkbox, etc.)
> covers most use-cases without this.

```python
ViewSpec(field_widgets={"status": "select"})
```

---

### `row_actions`

**Type:** `list[str]` | **Default:** `["edit", "delete"]`

Which per-row action buttons appear in the action toolbar above the table.
Supported values: `"edit"`, `"delete"`, `"view"`.

```python
ViewSpec(row_actions=["view", "edit"])   # no delete button
```

---

### `bulk_actions`

**Type:** `list[BulkAction]` | **Default:** `[]`

Bulk-action buttons shown above the table that operate on all selected rows.
Buttons are disabled until at least one row is selected.

Each `BulkAction` is a dataclass:

```python
@dataclass
class BulkAction:
    label: str                 # Button text
    mutation: dict[str, Any]   # Fields to set on every selected record
    confirm: str | None        # Optional message shown after apply;
                               # use {count} for the selection size
```

Example:

```python
from sqlmodel_ui.viewspec import ViewSpec
from sqlmodel_ui.widgets.bulk_actions import BulkAction

ViewSpec(
    bulk_actions=[
        BulkAction(
            label="Set Maintenance",
            mutation={"status": "maintenance"},
            confirm="{count} server(s) placed in maintenance.",
        ),
        BulkAction(
            label="Decommission",
            mutation={"status": "decommissioned", "managed": False},
            confirm="{count} server(s) decommissioned.",
        ),
    ]
)
```

---

### `views`

**Type:** `list[str]` | **Default:** `["table"]`

Which view types are mounted for this model. Currently `"table"` is the primary
view; `"detail"` and `"form"` are rendered on demand within the same Panel app.

---

### `default_view`

**Type:** `str` | **Default:** `"table"`

The view shown when the Panel app first loads.

---

### `sync_mode`

**Type:** `SyncMode` | **Default:** `SyncMode.WEBSOCKET`

How live data is delivered to connected browsers.

| Value                | Behaviour                                                    |
|----------------------|--------------------------------------------------------------|
| `SyncMode.WEBSOCKET` | Changes are pushed immediately via WebSocket (default).      |
| `SyncMode.POLL`      | Browser polls the REST endpoint every `sync_interval` secs.  |

```python
from sqlmodel_ui.viewspec import SyncMode, ViewSpec

ViewSpec(sync_mode=SyncMode.WEBSOCKET)
```

---

### `sync_interval`

**Type:** `float` | **Default:** `2.0`

Seconds between server-side diff checks when `sync_mode == SyncMode.WEBSOCKET`
(the `DataStream` poll loop interval), or between client-side REST polls when
`sync_mode == SyncMode.POLL`.

```python
ViewSpec(sync_interval=5.0)   # check for changes every 5 seconds
```

---

### `conflict_policy`

**Type:** `ConflictPolicy` | **Default:** `ConflictPolicy.LAST_WRITE_WINS`

How concurrent writes to the same record are resolved.

| Value                            | Behaviour                                                              |
|----------------------------------|------------------------------------------------------------------------|
| `ConflictPolicy.LAST_WRITE_WINS` | Latest write always persists (default).                                |
| `ConflictPolicy.REJECT_STALE`    | Write rejected if record changed since the client loaded it (409).     |
| `ConflictPolicy.MERGE_FIELDS`    | Non-conflicting field changes from concurrent writers are merged.      |

```python
from sqlmodel_ui.viewspec import ConflictPolicy, ViewSpec

ViewSpec(conflict_policy=ConflictPolicy.REJECT_STALE)
```

---

### `charts`

**Type:** `list[ChartSpec]` | **Default:** `[]`

Chart panels rendered in `ChartView`. Each `ChartSpec` configures one
Bokeh figure. When configured on a `ViewSpec`, they are accessible via
`ChartView(meta, view_spec)`.

```python
from sqlmodel_ui.viewspec import ChartSpec, ViewSpec

ViewSpec(charts=[
    ChartSpec(
        x="recorded_at",
        y="value",
        kind="line",           # "line" | "bar" | "scatter"
        group_by="name",       # split series by this field
        aggregate="mean",      # "count" | "sum" | "mean"
        title="Avg value by metric name",
    ),
    ChartSpec(x="id", y="size_bytes", kind="bar", title="Asset sizes"),
])
```

If no `ChartSpec` objects are provided, `ChartView` auto-detects two
numeric fields and renders a line chart.

---

### `page_size`

**Type:** `int` | **Default:** `50`

Number of rows shown per page in the table view.

```python
ViewSpec(page_size=100)
```

---

## Supporting classes

### `BulkAction`

```python
from sqlmodel_ui.widgets.bulk_actions import BulkAction   # correct import path

BulkAction(
    label="Approve",
    mutation={"status": "approved"},
    confirm="{count} record(s) approved.",
)
```

---

### `SyncMode`

```python
from sqlmodel_ui.viewspec import SyncMode

SyncMode.WEBSOCKET   # default — push via WS
SyncMode.POLL        # client polls REST endpoint
```

---

### `ConflictPolicy`

```python
from sqlmodel_ui.viewspec import ConflictPolicy

ConflictPolicy.LAST_WRITE_WINS   # default
ConflictPolicy.REJECT_STALE
ConflictPolicy.MERGE_FIELDS
```

---

### `ChartSpec`

```python
from sqlmodel_ui.viewspec import ChartSpec

ChartSpec(x="recorded_at", y="value", kind="line", title="CPU Usage")
ChartSpec(x="server_id", y="value", kind="bar", aggregate="mean", group_by="name")
```

---

### `DashboardSpec` / `ViewRef`

`ViewRef` points to one model's view for use in `build_composite_app()`.
`DashboardSpec` describes a named multi-model dashboard page.

```python
from sqlmodel_ui.viewspec import ViewRef, DashboardSpec

# ViewRef: one cell in a composite dashboard
ViewRef(
    model_class=Server,
    view="table",         # "table" | "chart"
    chart=ChartSpec(...), # used when view="chart"
    filters={"env": "production"},  # pre-filter data in this cell
    limit=10,             # cap rows shown in this cell
)

# build a standalone composite dashboard page
from sqlmodel_ui.views.composite import build_composite_app

dashboard = build_composite_app(
    rows=[
        [ViewRef(Server, view="table"), ViewRef(Incident, view="table")],
        [ViewRef(Metric,  view="chart")],
    ],
    title="Ops Dashboard",
    prefix="",
)
```

---

## Complete example

```python
from sqlmodel_ui import register
from sqlmodel_ui.viewspec import (
    ChartSpec,
    ConflictPolicy,
    SyncMode,
    ViewSpec,
)
from sqlmodel_ui.widgets.bulk_actions import BulkAction

spec = ViewSpec(
    hidden_fields=["raw_payload", "internal_hash"],
    readonly_fields=["id", "created_at"],
    editable_fields=[],            # empty = all non-PK fields editable
    field_order=["name", "status", "owner", "created_at", "id"],
    row_actions=["view", "edit", "delete"],
    bulk_actions=[
        BulkAction(
            label="Archive",
            mutation={"status": "archived"},
            confirm="{count} record(s) archived.",
        ),
    ],
    sync_mode=SyncMode.WEBSOCKET,
    sync_interval=2.0,
    conflict_policy=ConflictPolicy.LAST_WRITE_WINS,
    charts=[
        ChartSpec(x="id", y="score", kind="bar", title="Score by record"),
    ],
    page_size=50,
)

register(MyModel, engine=engine, view=spec)   # note: view=, not view_spec=
```
