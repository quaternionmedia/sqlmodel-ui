"""
views/chart.py — Aggregation / time-series chart view (Phase 5 + Phase 8)

Renders one or more Bokeh figures per ChartSpec, wrapped in panel.pane.Bokeh.
Subscribes to the DataStream and live-updates via on_mutation().

Phase 8 additions
-----------------
- Datetime x-axis with DatetimeTickFormatter + HoverTool datetime formatters
- HoverTool auto-added to every figure with formatted numeric/datetime tooltips
- New chart kinds: "area", "step", "hbar"
- Stacked bar chart (ChartSpec.stacked=True + kind="bar" + group_by)
- Custom Bokeh figure passthrough (ChartSpec.figure_factory)
- Panel filter widgets: DateRangePicker (date_range_filter=True) and
  MultiChoice (category_filter="field_name") rendered above the chart
- streaming_mode annotation (infrastructure for on_mutation streaming)

ChartSpec fields
----------------
x              — field name for the x-axis
y              — field name for the y-axis
kind           — "line"|"bar"|"scatter"|"area"|"step"|"hbar"  (default "line")
group_by       — field name to split series by (optional)
aggregate      — "count"|"sum"|"mean"  (optional aggregation)
title          — chart title (default: "{y} vs {x}")
stacked        — stacked vbar_stack when kind="bar" and group_by is set
streaming_mode — hint that chart expects append-only updates
date_range_filter — render a Panel DateRangePicker above the chart
category_filter   — field for MultiChoice series filter above the chart
figure_factory    — callable(pd.DataFrame) -> bokeh.Figure (full override)
"""
from __future__ import annotations

import datetime
from typing import Any

from sqlmodel_ui.bridge import ModelMeta
from sqlmodel_ui.views.base import BaseView
from sqlmodel_ui.viewspec import ChartSpec, ViewSpec


class ChartView(BaseView):
    """
    Chart view backed by Bokeh, rendered through Panel.

    Accepts a list of ChartSpec objects and renders one Bokeh figure per spec,
    stacked vertically.  If no specs are provided the view auto-detects a
    reasonable line chart from the first numeric fields.
    """

    name = "chart"

    def __init__(
        self,
        meta: ModelMeta,
        view_spec: ViewSpec | None = None,
        chart_specs: list[ChartSpec] | None = None,
    ) -> None:
        super().__init__(meta)
        self.view_spec = view_spec or ViewSpec()
        self.chart_specs: list[ChartSpec] = (
            chart_specs
            or (view_spec.charts if view_spec and view_spec.charts else [])
        )
        # Streaming: maps spec index → ColumnDataSource (populated on first render)
        self._sources: dict[int, Any] = {}

    # ------------------------------------------------------------------
    # BaseView interface
    # ------------------------------------------------------------------

    def render(self, data: list[dict[str, Any]]):
        import panel as pn
        import pandas as pd

        df = pd.DataFrame(data) if data else pd.DataFrame()

        specs = self.chart_specs or self._auto_specs(df)
        if not specs:
            return pn.pane.Markdown(
                f"## {self.meta.model_name.title()} Charts\n\n"
                "_No plottable fields found. Add numeric fields or configure "
                "`ViewSpec.charts` with `ChartSpec` objects._",
                sizing_mode="stretch_width",
            )

        panes = [self._build_chart_pane(df, i, spec) for i, spec in enumerate(specs)]
        return pn.Column(*panes, sizing_mode="stretch_width")

    def on_mutation(self, record_id: Any, changes: dict[str, Any] | None) -> None:
        """
        Called by the sync engine when a record changes.

        For specs with streaming_mode=True this will eventually append to the
        stored ColumnDataSource directly (live-streaming).
        For now the view relies on the DataStream triggering a full render().
        """

    # ------------------------------------------------------------------
    # Chart builders
    # ------------------------------------------------------------------

    def _build_chart_pane(self, df, idx: int, spec: ChartSpec):
        """Build one chart pane for *spec*, including any filter widgets."""
        import panel as pn

        title = spec.title or f"{spec.y} vs {spec.x}"

        # ---- figure_factory passthrough ----------------------------------------
        if spec.figure_factory is not None:
            plot_df = _apply_aggregation(df.copy(), spec)
            plot_df = _coerce_datetime_col(plot_df, spec.x)
            try:
                p = spec.figure_factory(plot_df)
                return pn.pane.Bokeh(p, sizing_mode="stretch_width")
            except Exception as exc:
                return pn.pane.Markdown(
                    f"_Chart '{title}': figure_factory raised: {exc}_",
                    sizing_mode="stretch_width",
                )

        # ---- Missing columns check --------------------------------------------
        if df.empty or spec.x not in df.columns or spec.y not in df.columns:
            return pn.pane.Markdown(
                f"_Chart '{title}': field(s) '{spec.x}'/'{spec.y}' not found in data._",
                sizing_mode="stretch_width",
            )

        # ---- Prepare base dataframe -------------------------------------------
        plot_df = _apply_aggregation(df.copy(), spec)
        plot_df = _coerce_datetime_col(plot_df, spec.x)

        if plot_df.empty:
            return pn.pane.Markdown(
                f"_Chart '{title}': no plottable data._",
                sizing_mode="stretch_width",
            )

        # ---- Determine datetime x axis ----------------------------------------
        is_datetime = _is_datetime_col(plot_df, spec.x)

        # ---- Bare chart factory (also used inside filter closures) ------------
        def _make_pane(filtered_df):
            if filtered_df.empty:
                return pn.pane.Markdown("_No data in selected range._")
            if spec.stacked and spec.group_by and spec.kind in ("bar",):
                return _build_stacked_bar(filtered_df, spec, title, is_datetime)
            return _build_series_figure(filtered_df, spec, title, is_datetime)

        # ---- Wrap with filter widgets ------------------------------------------
        if spec.date_range_filter or spec.category_filter:
            return _wrap_with_filters(plot_df, spec, is_datetime, _make_pane)

        return _make_pane(plot_df)

    # ------------------------------------------------------------------
    # Auto spec detection
    # ------------------------------------------------------------------

    def _auto_specs(self, df) -> list[ChartSpec]:
        if df.empty:
            return []
        numeric_cols = df.select_dtypes(include=["number"]).columns.tolist()
        if len(numeric_cols) < 2:
            return []
        return [ChartSpec(x=numeric_cols[0], y=numeric_cols[1], kind="line")]


# ---------------------------------------------------------------------------
# Data preparation helpers
# ---------------------------------------------------------------------------

def _is_datetime_col(df, col: str) -> bool:
    """Return True when *col* in *df* contains datetime-like values."""
    import pandas as pd
    if col not in df.columns:
        return False
    dtype = df[col].dtype
    if pd.api.types.is_datetime64_any_dtype(dtype):
        return True
    sample = df[col].dropna()
    if sample.empty:
        return False
    first = sample.iloc[0]
    return isinstance(first, (datetime.datetime, datetime.date))


def _coerce_datetime_col(df, col: str):
    """Convert *col* to pandas datetime if it contains datetime-like values."""
    import pandas as pd
    if col not in df.columns:
        return df
    if _is_datetime_col(df, col):
        df = df.copy()
        df[col] = pd.to_datetime(df[col], errors="coerce", utc=False)
        # Bokeh expects timezone-naive datetimes
        if hasattr(df[col].dt, "tz") and df[col].dt.tz is not None:
            df[col] = df[col].dt.tz_localize(None)
    return df


def _apply_aggregation(df, spec: ChartSpec):
    """Apply groupby / aggregation from *spec*, coerce y to numeric."""
    import pandas as pd

    agg_map = {"count": "count", "sum": "sum", "mean": "mean"}

    if spec.group_by and spec.aggregate:
        try:
            agg_fn = agg_map.get(spec.aggregate, "sum")
            df = df.groupby([spec.x, spec.group_by])[spec.y].agg(agg_fn).reset_index()
        except Exception:
            pass
    elif spec.aggregate:
        try:
            agg_fn = agg_map.get(spec.aggregate, "sum")
            df = df.groupby(spec.x)[spec.y].agg(agg_fn).reset_index()
        except Exception:
            pass

    try:
        df[spec.y] = pd.to_numeric(df[spec.y], errors="coerce")
        df = df.dropna(subset=[spec.y])
    except Exception:
        pass

    return df


# ---------------------------------------------------------------------------
# Figure builders
# ---------------------------------------------------------------------------

def _build_series_figure(df, spec: ChartSpec, title: str, is_datetime: bool):
    """Build a pn.pane.Bokeh for single / multi-series charts."""
    import panel as pn
    from bokeh.plotting import figure
    from bokeh.models import ColumnDataSource

    x_dtype = df[spec.x].dtype
    use_categorical = (
        (not is_datetime)
        and (x_dtype == object or str(x_dtype) == "category")
        and spec.kind != "hbar"
    )

    fig_kwargs: dict[str, Any] = dict(
        title=title,
        width=700,
        height=350,
        sizing_mode="stretch_width",
        toolbar_location="above",
    )
    if use_categorical:
        fig_kwargs["x_range"] = _unique_ordered([str(v) for v in df[spec.x].tolist()])
    elif spec.kind == "hbar":
        fig_kwargs["y_range"] = _unique_ordered([str(v) for v in df[spec.x].tolist()])

    p = figure(**fig_kwargs)

    if spec.kind != "hbar":
        p.xaxis.axis_label = spec.x
        p.yaxis.axis_label = spec.y
    else:
        p.yaxis.axis_label = spec.x
        p.xaxis.axis_label = spec.y

    if use_categorical and len(df) > 8:
        p.xaxis.major_label_orientation = 0.8

    if is_datetime:
        _apply_datetime_axis(p)

    # Series rendering
    if spec.group_by and spec.group_by in df.columns:
        groups = df[spec.group_by].unique().tolist()
        pal = _palette(len(groups))
        for i, grp in enumerate(groups):
            sub = df[df[spec.group_by] == grp]
            sx = (
                [str(v) for v in sub[spec.x].tolist()] if use_categorical
                else sub[spec.x].tolist()
            )
            src = ColumnDataSource({"x": sx, "y": sub[spec.y].tolist()})
            _draw_series(p, spec.kind, src, pal[i % len(pal)], legend_label=str(grp))
        p.legend.location = "top_left"
        p.legend.click_policy = "hide"
    else:
        x_data = (
            [str(v) for v in df[spec.x].tolist()] if use_categorical
            else df[spec.x].tolist()
        )
        src = ColumnDataSource({"x": x_data, "y": df[spec.y].tolist()})
        _draw_series(p, spec.kind, src, "#1a73e8")

    _add_hover(p, spec.x, spec.y, is_datetime, spec.kind)

    return pn.pane.Bokeh(p, sizing_mode="stretch_width")


def _build_stacked_bar(df, spec: ChartSpec, title: str, is_datetime: bool):
    """Build a stacked vbar_stack Bokeh figure."""
    import panel as pn
    from bokeh.plotting import figure
    from bokeh.models import ColumnDataSource

    try:
        agg_fn = {"count": "count", "sum": "sum", "mean": "mean"}.get(
            spec.aggregate or "sum", "sum"
        )
        pivot = (
            df.groupby([spec.x, spec.group_by])[spec.y]
            .agg(agg_fn)
            .unstack(fill_value=0)
            .reset_index()
        )
    except Exception:
        return pn.pane.Markdown(f"_Chart '{title}': could not pivot for stacked bar._")

    stackers = [str(c) for c in pivot.columns if c != spec.x]
    if not stackers:
        return pn.pane.Markdown(f"_Chart '{title}': no groups for stacking._")

    x_vals = [str(v) for v in pivot[spec.x].tolist()]
    pal = _palette(len(stackers))

    src_dict: dict[str, Any] = {"x": x_vals}
    for s, col in zip(stackers, [c for c in pivot.columns if c != spec.x]):
        src_dict[s] = pivot[col].tolist()

    src = ColumnDataSource(src_dict)

    p = figure(
        title=title,
        x_range=_unique_ordered(x_vals),
        height=350,
        sizing_mode="stretch_width",
        toolbar_location="above",
    )
    p.xaxis.axis_label = spec.x
    p.yaxis.axis_label = spec.y
    if len(x_vals) > 8:
        p.xaxis.major_label_orientation = 0.8

    p.vbar_stack(
        stackers,
        x="x",
        width=0.7,
        color=pal[: len(stackers)],
        source=src,
        legend_label=stackers,
    )
    p.legend.location = "top_left"
    p.legend.click_policy = "hide"

    return pn.pane.Bokeh(p, sizing_mode="stretch_width")


# ---------------------------------------------------------------------------
# Filter widget wrapper
# ---------------------------------------------------------------------------

def _wrap_with_filters(df, spec: ChartSpec, is_datetime: bool, make_pane_fn):
    """Wrap *make_pane_fn* with Panel DateRangePicker and/or MultiChoice."""
    import panel as pn
    import pandas as pd

    widgets: list = []

    date_picker = None
    if spec.date_range_filter and is_datetime and spec.x in df.columns:
        x_vals = pd.to_datetime(df[spec.x].dropna())
        start = x_vals.min().to_pydatetime().date() if not x_vals.empty else None
        end = x_vals.max().to_pydatetime().date() if not x_vals.empty else None
        date_picker = pn.widgets.DateRangePicker(
            name="Date range",
            value=(start, end) if (start and end) else None,
            sizing_mode="stretch_width",
        )
        widgets.append(date_picker)

    cat_select = None
    if spec.category_filter and spec.category_filter in df.columns:
        options = sorted(
            [str(v) for v in df[spec.category_filter].dropna().unique().tolist()]
        )
        cat_select = pn.widgets.MultiChoice(
            name=spec.category_filter,
            options=options,
            value=options,
            sizing_mode="stretch_width",
        )
        widgets.append(cat_select)

    def _filtered(date_range=None, categories=None):
        filtered = df.copy()
        if date_range and date_range[0] and date_range[1] and spec.x in filtered.columns:
            try:
                x_col = pd.to_datetime(filtered[spec.x], errors="coerce")
                lo = pd.Timestamp(date_range[0])
                hi = pd.Timestamp(date_range[1]) + pd.Timedelta(days=1)
                filtered = filtered[(x_col >= lo) & (x_col <= hi)]
            except Exception:
                pass
        if (
            categories is not None
            and spec.category_filter
            and spec.category_filter in filtered.columns
        ):
            if categories:
                filtered = filtered[
                    filtered[spec.category_filter].astype(str).isin(categories)
                ]
        return make_pane_fn(filtered)

    if date_picker is not None and cat_select is not None:
        chart_pane = pn.bind(_filtered, date_range=date_picker, categories=cat_select)
    elif date_picker is not None:
        chart_pane = pn.bind(_filtered, date_range=date_picker)
    elif cat_select is not None:
        chart_pane = pn.bind(_filtered, categories=cat_select)
    else:
        return make_pane_fn(df)

    return pn.Column(*widgets, chart_pane, sizing_mode="stretch_width")


# ---------------------------------------------------------------------------
# Bokeh axis / tooltip helpers
# ---------------------------------------------------------------------------

def _apply_datetime_axis(p) -> None:
    """Apply DatetimeTickFormatter to the x-axis of *p*."""
    from bokeh.models import DatetimeTickFormatter
    p.xaxis.formatter = DatetimeTickFormatter(
        hours="%H:%M",
        days="%d %b",
        months="%b %Y",
        years="%Y",
    )
    p.xaxis.major_label_orientation = 0.6


def _add_hover(p, x_label: str, y_label: str, is_datetime: bool, kind: str = "line") -> None:
    """Add a HoverTool with appropriate formatters."""
    from bokeh.models import HoverTool

    if kind == "hbar":
        hover = HoverTool(tooltips=[(x_label, "@x"), (y_label, "@y{0,0.00}")])
    elif is_datetime:
        hover = HoverTool(
            tooltips=[(x_label, "@x{%F %H:%M}"), (y_label, "@y{0,0.00}")],
            formatters={"@x": "datetime"},
            mode="vline",
        )
    else:
        hover = HoverTool(
            tooltips=[(x_label, "@x"), (y_label, "@y{0,0.00}")],
            mode="vline",
        )

    p.add_tools(hover)


def _draw_series(p, kind: str, src, color: str, legend_label: str | None = None) -> None:
    """Draw one series on *p* using *kind*."""
    kw: dict[str, Any] = {"source": src, "color": color}
    if legend_label is not None:
        kw["legend_label"] = legend_label

    if kind == "bar":
        p.vbar(x="x", top="y", width=0.7, **kw)
    elif kind == "scatter":
        p.scatter(x="x", y="y", size=8, **kw)
    elif kind == "area":
        p.varea(x="x", y1=0, y2="y", fill_alpha=0.4, **kw)
        p.line(x="x", y="y", line_width=1.5, **kw)
    elif kind == "step":
        p.step(x="x", y="y", line_width=2, mode="before", **kw)
    elif kind == "hbar":
        p.hbar(y="x", right="y", height=0.7, **kw)
    else:  # line (default)
        p.line(x="x", y="y", line_width=2, **kw)
        p.scatter(x="x", y="y", size=5, **kw)


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------

_DEFAULT_PALETTE = [
    "#1a73e8", "#e8710a", "#0f9d58", "#db4437",
    "#ab47bc", "#00acc1", "#ff7043", "#9e9d24",
]


def _palette(n: int) -> list[str]:
    """Return *n* hex colour strings (cycles through _DEFAULT_PALETTE)."""
    return [_DEFAULT_PALETTE[i % len(_DEFAULT_PALETTE)] for i in range(n)]


def _unique_ordered(values: list) -> list:
    """Return deduplicated list preserving first-occurrence order."""
    seen: set = set()
    result = []
    for v in values:
        if v not in seen:
            seen.add(v)
            result.append(v)
    return result
