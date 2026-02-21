"""
tests/test_phase8.py — Phase 8: Enhanced Charts & Panel Visualizations

Covers:
  - New ChartSpec fields (stacked, streaming_mode, date_range_filter,
    category_filter, figure_factory) accepted without error
  - HoverTool is present on every rendered Bokeh figure
  - Datetime x-axis: DatetimeTickFormatter applied when x column is datetime
  - New chart kinds: area, step, hbar all render without error
  - Stacked bar chart (stacked=True) renders a vbar_stack figure
  - figure_factory: callable is invoked with the prepared dataframe
  - date_range_filter=True wraps chart in a Panel Column with DateRangePicker
  - category_filter wraps chart in a Panel Column with MultiChoice
  - _is_datetime_col / _coerce_datetime_col helpers work correctly
  - _unique_ordered deduplicates while preserving order
  - Existing Phase 5 tests still pass (backward compatibility)
"""
from __future__ import annotations

import datetime

import pytest
from sqlmodel import Field, SQLModel, create_engine, Session
from sqlalchemy.pool import StaticPool

from sqlmodel_ui.viewspec import ChartSpec, ViewSpec
from sqlmodel_ui.bridge import build_model_meta as bridge_model


# ---------------------------------------------------------------------------
# Test models
# ---------------------------------------------------------------------------

class MetricRow(SQLModel, table=True):
    __table_args__ = {"extend_existing": True}
    id: int | None = Field(default=None, primary_key=True)
    name: str = "cpu"
    server: str = "web-01"
    value: float = 0.0
    recorded_at: datetime.datetime | None = Field(default=None)


class SalesRow(SQLModel, table=True):
    __table_args__ = {"extend_existing": True}
    id: int | None = Field(default=None, primary_key=True)
    region: str = "north"
    product: str = "widget"
    revenue: float = 0.0


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def metric_engine():
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(eng)
    return eng


@pytest.fixture()
def metric_data():
    now = datetime.datetime(2025, 1, 15, 12, 0, 0)
    return [
        {
            "id": i,
            "name": "cpu" if i % 2 == 0 else "mem",
            "server": "web-01" if i % 3 == 0 else "web-02",
            "value": float(i * 5 + 10),
            "recorded_at": now - datetime.timedelta(hours=i),
        }
        for i in range(12)
    ]


@pytest.fixture()
def sales_data():
    return [
        {"id": 1, "region": "north", "product": "widget", "revenue": 100.0},
        {"id": 2, "region": "south", "product": "widget", "revenue": 80.0},
        {"id": 3, "region": "north", "product": "gadget", "revenue": 200.0},
        {"id": 4, "region": "south", "product": "gadget", "revenue": 150.0},
        {"id": 5, "region": "east",  "product": "widget", "revenue": 120.0},
    ]


@pytest.fixture()
def metric_meta():
    return bridge_model(MetricRow)


@pytest.fixture()
def sales_meta():
    return bridge_model(SalesRow)


# ---------------------------------------------------------------------------
# ChartSpec Phase 8 fields
# ---------------------------------------------------------------------------

class TestChartSpecPhase8Fields:
    def test_stacked_default_false(self):
        spec = ChartSpec(x="region", y="revenue", kind="bar")
        assert spec.stacked is False

    def test_stacked_true(self):
        spec = ChartSpec(x="region", y="revenue", kind="bar", group_by="product", stacked=True)
        assert spec.stacked is True

    def test_streaming_mode_default_false(self):
        spec = ChartSpec(x="recorded_at", y="value")
        assert spec.streaming_mode is False

    def test_streaming_mode_true(self):
        spec = ChartSpec(x="recorded_at", y="value", streaming_mode=True)
        assert spec.streaming_mode is True

    def test_date_range_filter_default_false(self):
        spec = ChartSpec(x="recorded_at", y="value")
        assert spec.date_range_filter is False

    def test_category_filter_default_none(self):
        spec = ChartSpec(x="recorded_at", y="value")
        assert spec.category_filter is None

    def test_figure_factory_default_none(self):
        spec = ChartSpec(x="x", y="y")
        assert spec.figure_factory is None

    def test_all_new_fields_together(self):
        def my_factory(df):
            from bokeh.plotting import figure
            return figure()

        spec = ChartSpec(
            x="recorded_at",
            y="value",
            kind="line",
            stacked=False,
            streaming_mode=True,
            date_range_filter=True,
            category_filter="name",
            figure_factory=my_factory,
        )
        assert spec.figure_factory is my_factory
        assert spec.category_filter == "name"


# ---------------------------------------------------------------------------
# HoverTool present on rendered figures
# ---------------------------------------------------------------------------

class TestHoverTool:
    def _get_bokeh_figure(self, pane):
        """Extract the Bokeh figure from a pn.pane.Bokeh."""
        import panel as pn
        if isinstance(pane, pn.pane.Bokeh):
            return pane.object
        # pn.Column wrapping a pn.pane.Bokeh
        if isinstance(pane, pn.Column):
            for child in pane.objects:
                result = self._get_bokeh_figure(child)
                if result is not None:
                    return result
        return None

    def _chart_view(self, meta, spec, data):
        from sqlmodel_ui.views.chart import ChartView
        cv = ChartView(meta, ViewSpec(charts=[spec]))
        col = cv.render(data)
        import panel as pn
        # col is a pn.Column with one pane
        pane = col.objects[0] if isinstance(col, pn.Column) and col.objects else col
        return self._get_bokeh_figure(pane)

    def test_hover_tool_on_line_chart(self, metric_meta, metric_data):
        from bokeh.models import HoverTool
        spec = ChartSpec(x="id", y="value", kind="line")
        fig = self._chart_view(metric_meta, spec, metric_data)
        assert fig is not None
        hover_tools = [t for t in fig.tools if isinstance(t, HoverTool)]
        assert hover_tools, "Line chart should have a HoverTool"

    def test_hover_tool_on_bar_chart(self, metric_meta, metric_data):
        from bokeh.models import HoverTool
        spec = ChartSpec(x="name", y="value", kind="bar", aggregate="mean")
        fig = self._chart_view(metric_meta, spec, metric_data)
        assert fig is not None
        hover_tools = [t for t in fig.tools if isinstance(t, HoverTool)]
        assert hover_tools, "Bar chart should have a HoverTool"

    def test_hover_tool_on_scatter_chart(self, metric_meta, metric_data):
        from bokeh.models import HoverTool
        spec = ChartSpec(x="id", y="value", kind="scatter")
        fig = self._chart_view(metric_meta, spec, metric_data)
        assert fig is not None
        hover_tools = [t for t in fig.tools if isinstance(t, HoverTool)]
        assert hover_tools, "Scatter chart should have a HoverTool"


# ---------------------------------------------------------------------------
# Datetime x-axis
# ---------------------------------------------------------------------------

class TestDatetimeAxis:
    def test_datetime_col_detected(self, metric_data):
        import pandas as pd
        from sqlmodel_ui.views.chart import _is_datetime_col

        df = pd.DataFrame(metric_data)
        assert _is_datetime_col(df, "recorded_at") is True
        assert _is_datetime_col(df, "value") is False
        assert _is_datetime_col(df, "name") is False

    def test_datetime_col_not_detected_on_missing(self, metric_data):
        import pandas as pd
        from sqlmodel_ui.views.chart import _is_datetime_col

        df = pd.DataFrame(metric_data)
        assert _is_datetime_col(df, "nonexistent_col") is False

    def test_coerce_datetime_converts_column(self, metric_data):
        import pandas as pd
        from sqlmodel_ui.views.chart import _coerce_datetime_col

        df = pd.DataFrame(metric_data)
        result = _coerce_datetime_col(df, "recorded_at")
        assert pd.api.types.is_datetime64_any_dtype(result["recorded_at"])

    def test_coerce_datetime_noop_on_numeric(self, metric_data):
        import pandas as pd
        from sqlmodel_ui.views.chart import _coerce_datetime_col

        df = pd.DataFrame(metric_data)
        result = _coerce_datetime_col(df, "value")
        assert result["value"].equals(df["value"])

    def test_datetime_axis_formatter_applied(self, metric_meta, metric_data):
        import panel as pn
        from bokeh.models import DatetimeTickFormatter
        from sqlmodel_ui.views.chart import ChartView

        spec = ChartSpec(x="recorded_at", y="value", kind="line")
        cv = ChartView(metric_meta, ViewSpec(charts=[spec]))
        col = cv.render(metric_data)

        # Dig out the Bokeh figure
        pane = col.objects[0] if isinstance(col, pn.Column) and col.objects else col
        assert isinstance(pane, pn.pane.Bokeh), f"Expected pn.pane.Bokeh, got {type(pane)}"
        fig = pane.object
        assert isinstance(fig.xaxis.formatter, DatetimeTickFormatter)

    def test_datetime_hover_uses_datetime_formatter(self, metric_meta, metric_data):
        import panel as pn
        from bokeh.models import HoverTool
        from sqlmodel_ui.views.chart import ChartView

        spec = ChartSpec(x="recorded_at", y="value", kind="line")
        cv = ChartView(metric_meta, ViewSpec(charts=[spec]))
        col = cv.render(metric_data)

        pane = col.objects[0] if isinstance(col, pn.Column) and col.objects else col
        fig = pane.object
        hover_tools = [t for t in fig.tools if isinstance(t, HoverTool)]
        assert hover_tools
        ht = hover_tools[0]
        assert ht.formatters and "@x" in ht.formatters
        assert ht.formatters["@x"] == "datetime"


# ---------------------------------------------------------------------------
# New chart kinds
# ---------------------------------------------------------------------------

class TestNewChartKinds:
    def _render_kind(self, meta, data, kind, x="id", y="value"):
        import panel as pn
        from sqlmodel_ui.views.chart import ChartView

        spec = ChartSpec(x=x, y=y, kind=kind)
        cv = ChartView(meta, ViewSpec(charts=[spec]))
        result = cv.render(data)
        assert isinstance(result, pn.viewable.Viewable)
        return result

    def test_area_chart_renders(self, metric_meta, metric_data):
        self._render_kind(metric_meta, metric_data, "area")

    def test_step_chart_renders(self, metric_meta, metric_data):
        self._render_kind(metric_meta, metric_data, "step")

    def test_hbar_chart_renders(self, metric_meta, metric_data):
        self._render_kind(metric_meta, metric_data, "hbar", x="name", y="value")

    def test_area_chart_returns_bokeh_pane(self, metric_meta, metric_data):
        import panel as pn
        from sqlmodel_ui.views.chart import ChartView

        spec = ChartSpec(x="id", y="value", kind="area")
        cv = ChartView(metric_meta, ViewSpec(charts=[spec]))
        col = cv.render(metric_data)
        pane = col.objects[0] if isinstance(col, pn.Column) and col.objects else col
        assert isinstance(pane, pn.pane.Bokeh)

    def test_step_chart_has_step_renderers(self, metric_meta, metric_data):
        import panel as pn
        from bokeh.models.glyphs import Step
        from sqlmodel_ui.views.chart import ChartView

        spec = ChartSpec(x="id", y="value", kind="step")
        cv = ChartView(metric_meta, ViewSpec(charts=[spec]))
        col = cv.render(metric_data)
        pane = col.objects[0] if isinstance(col, pn.Column) and col.objects else col
        fig = pane.object
        step_renderers = [r for r in fig.renderers if isinstance(r.glyph, Step)]
        assert step_renderers, "Step chart should have Step renderers"

    def test_hbar_chart_has_hbar_renderers(self, metric_meta, metric_data):
        import panel as pn
        from bokeh.models.glyphs import HBar
        from sqlmodel_ui.views.chart import ChartView

        spec = ChartSpec(x="name", y="value", kind="hbar", aggregate="mean")
        cv = ChartView(metric_meta, ViewSpec(charts=[spec]))
        col = cv.render(metric_data)
        pane = col.objects[0] if isinstance(col, pn.Column) and col.objects else col
        fig = pane.object
        hbar_renderers = [r for r in fig.renderers if isinstance(r.glyph, HBar)]
        assert hbar_renderers, "hbar chart should have HBar renderers"


# ---------------------------------------------------------------------------
# Stacked bar chart
# ---------------------------------------------------------------------------

class TestStackedBar:
    def test_stacked_renders_without_error(self, sales_meta, sales_data):
        import panel as pn
        from sqlmodel_ui.views.chart import ChartView

        spec = ChartSpec(
            x="region", y="revenue", kind="bar",
            group_by="product", aggregate="sum", stacked=True,
        )
        cv = ChartView(sales_meta, ViewSpec(charts=[spec]))
        col = cv.render(sales_data)
        assert isinstance(col, pn.viewable.Viewable)

    def test_stacked_returns_bokeh_pane(self, sales_meta, sales_data):
        import panel as pn
        from sqlmodel_ui.views.chart import ChartView

        spec = ChartSpec(
            x="region", y="revenue", kind="bar",
            group_by="product", aggregate="sum", stacked=True,
        )
        cv = ChartView(sales_meta, ViewSpec(charts=[spec]))
        col = cv.render(sales_data)
        pane = col.objects[0] if isinstance(col, pn.Column) and col.objects else col
        assert isinstance(pane, pn.pane.Bokeh)

    def test_non_stacked_bar_still_works(self, sales_meta, sales_data):
        import panel as pn
        from sqlmodel_ui.views.chart import ChartView

        spec = ChartSpec(
            x="region", y="revenue", kind="bar",
            group_by="product", aggregate="sum", stacked=False,
        )
        cv = ChartView(sales_meta, ViewSpec(charts=[spec]))
        col = cv.render(sales_data)
        assert isinstance(col, pn.viewable.Viewable)


# ---------------------------------------------------------------------------
# figure_factory passthrough
# ---------------------------------------------------------------------------

class TestFigureFactory:
    def test_factory_is_called(self, metric_meta, metric_data):
        from bokeh.plotting import figure
        import panel as pn
        from sqlmodel_ui.views.chart import ChartView

        call_log: list = []

        def my_factory(df):
            call_log.append(df.shape)
            return figure(title="custom")

        spec = ChartSpec(x="id", y="value", figure_factory=my_factory)
        cv = ChartView(metric_meta, ViewSpec(charts=[spec]))
        col = cv.render(metric_data)

        assert call_log, "figure_factory should have been called"

    def test_factory_result_wrapped_in_bokeh_pane(self, metric_meta, metric_data):
        from bokeh.plotting import figure
        import panel as pn
        from sqlmodel_ui.views.chart import ChartView

        def my_factory(df):
            return figure(title="custom figure")

        spec = ChartSpec(x="id", y="value", figure_factory=my_factory)
        cv = ChartView(metric_meta, ViewSpec(charts=[spec]))
        col = cv.render(metric_data)

        pane = col.objects[0] if isinstance(col, pn.Column) and col.objects else col
        assert isinstance(pane, pn.pane.Bokeh)
        assert pane.object.title.text == "custom figure"

    def test_factory_error_returns_markdown(self, metric_meta, metric_data):
        import panel as pn
        from sqlmodel_ui.views.chart import ChartView

        def broken_factory(df):
            raise RuntimeError("factory exploded")

        spec = ChartSpec(x="id", y="value", figure_factory=broken_factory)
        cv = ChartView(metric_meta, ViewSpec(charts=[spec]))
        col = cv.render(metric_data)

        pane = col.objects[0] if isinstance(col, pn.Column) and col.objects else col
        assert isinstance(pane, pn.pane.Markdown)
        assert "factory exploded" in pane.object


# ---------------------------------------------------------------------------
# date_range_filter widget
# ---------------------------------------------------------------------------

class TestDateRangeFilter:
    def test_date_range_filter_returns_column(self, metric_meta, metric_data):
        import panel as pn
        from sqlmodel_ui.views.chart import ChartView

        spec = ChartSpec(x="recorded_at", y="value", kind="line", date_range_filter=True)
        cv = ChartView(metric_meta, ViewSpec(charts=[spec]))
        col = cv.render(metric_data)

        pane = col.objects[0] if isinstance(col, pn.Column) and col.objects else col
        assert isinstance(pane, pn.Column), (
            f"date_range_filter=True should wrap chart in pn.Column, got {type(pane)}"
        )

    def test_date_range_filter_has_date_range_picker(self, metric_meta, metric_data):
        import panel as pn
        from sqlmodel_ui.views.chart import ChartView

        spec = ChartSpec(x="recorded_at", y="value", kind="line", date_range_filter=True)
        cv = ChartView(metric_meta, ViewSpec(charts=[spec]))
        col = cv.render(metric_data)

        pane = col.objects[0] if isinstance(col, pn.Column) and col.objects else col
        assert isinstance(pane, pn.Column)
        picker_widgets = [
            w for w in pane.objects if isinstance(w, pn.widgets.DateRangePicker)
        ]
        assert picker_widgets, "date_range_filter=True should include a DateRangePicker"

    def test_date_range_filter_false_no_column_wrapper(self, metric_meta, metric_data):
        import panel as pn
        from sqlmodel_ui.views.chart import ChartView

        spec = ChartSpec(x="recorded_at", y="value", kind="line", date_range_filter=False)
        cv = ChartView(metric_meta, ViewSpec(charts=[spec]))
        col = cv.render(metric_data)

        pane = col.objects[0] if isinstance(col, pn.Column) and col.objects else col
        # Without filter, should be a direct pn.pane.Bokeh
        assert isinstance(pane, pn.pane.Bokeh)


# ---------------------------------------------------------------------------
# category_filter widget
# ---------------------------------------------------------------------------

class TestCategoryFilter:
    def test_category_filter_returns_column(self, metric_meta, metric_data):
        import panel as pn
        from sqlmodel_ui.views.chart import ChartView

        spec = ChartSpec(x="id", y="value", kind="line", category_filter="name")
        cv = ChartView(metric_meta, ViewSpec(charts=[spec]))
        col = cv.render(metric_data)

        pane = col.objects[0] if isinstance(col, pn.Column) and col.objects else col
        assert isinstance(pane, pn.Column), (
            f"category_filter should wrap chart in pn.Column, got {type(pane)}"
        )

    def test_category_filter_has_multi_choice(self, metric_meta, metric_data):
        import panel as pn
        from sqlmodel_ui.views.chart import ChartView

        spec = ChartSpec(x="id", y="value", kind="line", category_filter="name")
        cv = ChartView(metric_meta, ViewSpec(charts=[spec]))
        col = cv.render(metric_data)

        pane = col.objects[0] if isinstance(col, pn.Column) and col.objects else col
        mc_widgets = [
            w for w in pane.objects if isinstance(w, pn.widgets.MultiChoice)
        ]
        assert mc_widgets, "category_filter should include a MultiChoice widget"

    def test_category_filter_options_from_data(self, metric_meta, metric_data):
        import panel as pn
        from sqlmodel_ui.views.chart import ChartView

        spec = ChartSpec(x="id", y="value", kind="line", category_filter="name")
        cv = ChartView(metric_meta, ViewSpec(charts=[spec]))
        col = cv.render(metric_data)

        pane = col.objects[0] if isinstance(col, pn.Column) and col.objects else col
        mc = next(w for w in pane.objects if isinstance(w, pn.widgets.MultiChoice))
        # metric_data has "cpu" and "mem"
        assert set(mc.options) == {"cpu", "mem"}


# ---------------------------------------------------------------------------
# Utility helpers
# ---------------------------------------------------------------------------

class TestUtilHelpers:
    def test_unique_ordered_deduplicates(self):
        from sqlmodel_ui.views.chart import _unique_ordered
        result = _unique_ordered(["b", "a", "b", "c", "a"])
        assert result == ["b", "a", "c"]

    def test_unique_ordered_empty(self):
        from sqlmodel_ui.views.chart import _unique_ordered
        assert _unique_ordered([]) == []

    def test_palette_length(self):
        from sqlmodel_ui.views.chart import _palette
        assert len(_palette(3)) == 3
        assert len(_palette(10)) == 10  # wraps

    def test_palette_values_are_hex(self):
        from sqlmodel_ui.views.chart import _palette
        for colour in _palette(5):
            assert colour.startswith("#")
            assert len(colour) == 7


# ---------------------------------------------------------------------------
# Backward-compatibility: Phase 5 ChartSpec still works
# ---------------------------------------------------------------------------

class TestBackwardCompatibility:
    def test_old_chartspec_still_renders(self):
        import panel as pn
        from sqlmodel_ui.views.chart import ChartView
        from sqlmodel import Field, SQLModel

        class Product(SQLModel, table=True):
            __table_args__ = {"extend_existing": True}
            id: int | None = Field(default=None, primary_key=True)
            name: str = "x"
            price: float = 0.0
            category: str = "a"

        meta = bridge_model(Product)
        data = [
            {"id": 1, "name": "A", "price": 10.0, "category": "hardware"},
            {"id": 2, "name": "B", "price": 20.0, "category": "software"},
        ]
        # Old-style ChartSpec without Phase 8 fields
        spec = ChartSpec(x="id", y="price", kind="bar", title="Price Chart")
        cv = ChartView(meta, ViewSpec(charts=[spec]))
        result = cv.render(data)
        assert isinstance(result, pn.viewable.Viewable)

    def test_group_by_line_still_renders(self, metric_meta, metric_data):
        import panel as pn
        from sqlmodel_ui.views.chart import ChartView

        spec = ChartSpec(
            x="id", y="value", kind="line",
            group_by="name", title="Values by name",
        )
        cv = ChartView(metric_meta, ViewSpec(charts=[spec]))
        result = cv.render(metric_data)
        assert isinstance(result, pn.viewable.Viewable)
