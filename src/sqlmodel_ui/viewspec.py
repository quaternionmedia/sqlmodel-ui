"""
viewspec.py — ViewSpec configuration object

Consumers pass a ViewSpec to ``register()`` to customise how a model is
displayed and edited without touching sqlmodel-ui internals.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable


class SyncMode(str, Enum):
    WEBSOCKET = "websocket"
    POLL = "poll"


class ConflictPolicy(str, Enum):
    LAST_WRITE_WINS = "last_write_wins"
    REJECT_STALE = "reject_stale"
    MERGE_FIELDS = "merge_fields"


@dataclass
class ChartSpec:
    """
    Configuration for a single chart in a view.

    Basic usage::

        ChartSpec(x="recorded_at", y="value", kind="line", group_by="name")

    Phase 8 additions
    -----------------
    stacked         — stacked bar chart (requires group_by + kind="bar")
    streaming_mode  — mark chart as append-only; on_mutation() streams new rows
    date_range_filter — render a DateRangePicker above the chart
    category_filter — field name whose unique values drive a MultiChoice series filter
    figure_factory  — callable(pd.DataFrame) -> bokeh.Figure for full custom figures
    """
    x: str
    y: str
    kind: str = "line"            # "line"|"bar"|"scatter"|"area"|"step"|"hbar"
    group_by: str | None = None
    aggregate: str | None = None  # "count" | "sum" | "mean"
    title: str | None = None
    # Phase 8 fields
    stacked: bool = False                  # stacked vbar_stack when kind="bar"
    streaming_mode: bool = False           # hint for live-append updates
    date_range_filter: bool = False        # Panel DateRangePicker above chart
    category_filter: str | None = None    # field for MultiChoice series filter
    figure_factory: Any = None            # callable(df) -> bokeh.Figure


@dataclass
class ViewSpec:
    """
    Per-model view configuration.

    All fields are optional; zero-config is a valid ViewSpec.
    """
    # Field visibility and order
    hidden_fields: list[str] = field(default_factory=list)
    readonly_fields: list[str] = field(default_factory=list)
    editable_fields: list[str] = field(default_factory=list)
    field_order: list[str] = field(default_factory=list)

    # Custom widget overrides: field_name → registered widget name
    field_widgets: dict[str, str] = field(default_factory=dict)

    # Row-level actions shown in the action column
    row_actions: list[str] = field(default_factory=lambda: ["edit", "delete"])

    # Bulk action toolbar (Phase 2+)
    bulk_actions: list[Any] = field(default_factory=list)

    # Which views are available (default: table only)
    views: list[str | Any] = field(default_factory=lambda: ["table"])

    # Default view to show on load
    default_view: str = "table"

    # Sync engine settings (Phase 3)
    sync_mode: SyncMode = SyncMode.WEBSOCKET
    sync_interval: float = 2.0   # seconds, used when sync_mode == POLL
    conflict_policy: ConflictPolicy = ConflictPolicy.LAST_WRITE_WINS

    # Charts (Phase 5)
    charts: list[ChartSpec] = field(default_factory=list)

    # Pagination
    page_size: int = 50

    def is_callable(self) -> bool:
        """True when ViewSpec itself is a callable (dynamic per-request config)."""
        return False


@dataclass
class DashboardSpec:
    """Configuration for a custom multi-model dashboard page."""
    name: str
    path: str
    layout: list[list[Any]]    # 2-D grid of ViewRef objects


@dataclass
class ViewRef:
    """Reference to a specific model view for use in DashboardSpec.layout."""
    model_class: type
    view: str = "table"
    chart: ChartSpec | None = None
    filters: dict[str, Any] = field(default_factory=dict)
    limit: int | None = None
