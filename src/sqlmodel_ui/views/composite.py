"""
views/composite.py — Multi-view composition (Phase 5 + QoL pass)

Arranges multiple views in a responsive grid layout for dashboard-style
pages.  Each cell is wrapped in a titled ``pn.Card``.

Layout behaviour
----------------
* Single-ref rows → card spans full width.
* Multi-ref rows  → cards sit side-by-side, wrapping on narrow viewports
  (using ``pn.FlexBox`` with CSS ``flex: 1 1 <min_width>``).
* A KPI summary bar above the grid shows live record counts for every
  registered model.

Public API
----------
CompositeView(meta, view_spec)
    BaseView subclass — renders a single-model multi-chart dashboard.

build_composite_app(specs, prefix="")
    Factory function that accepts a 2-D list of ViewRef objects (or
    ``(model_name, view_name)`` tuples) and returns a Panel app factory
    callable suitable for passing to ``add_applications()``.
"""
from __future__ import annotations

from typing import Any

from sqlmodel_ui.bridge import ModelMeta
from sqlmodel_ui.views.base import BaseView
from sqlmodel_ui.viewspec import ViewSpec


class CompositeView(BaseView):
    """
    Composite view that arranges child views in a responsive Panel layout.

    Usage::

        from sqlmodel_ui.views.composite import CompositeView
        from sqlmodel_ui.viewspec import ViewRef

        cv = CompositeView(
            meta=server_meta,
            child_refs=[
                ViewRef(Server, view="table"),
                ViewRef(Incident, view="table"),
            ],
        )
        panel_obj = cv.render([])

    Parameters
    ----------
    meta:        ModelMeta of the "primary" model (used for the page title).
    view_spec:   ViewSpec for the primary model.
    child_refs:  List of ``ViewRef`` objects (or ``(model_name, view)`` tuples).
                 Each becomes one card in the FlexBox grid.
    columns:     Number of columns in the grid (default 2).
    """

    name = "composite"

    def __init__(
        self,
        meta: ModelMeta,
        view_spec: ViewSpec | None = None,
        child_refs: list[Any] | None = None,
        columns: int = 2,
    ) -> None:
        super().__init__(meta)
        self.view_spec = view_spec or ViewSpec()
        self.child_refs = child_refs or []
        self.columns = columns

    def render(self, data: list[dict[str, Any]]):  # noqa: D102
        import panel as pn

        if not self.child_refs:
            return pn.pane.Markdown(
                "_CompositeView: no child views configured. "
                "Pass `child_refs=[ViewRef(...), ...]`._",
                sizing_mode="stretch_width",
            )

        cards = [c for ref in self.child_refs if (c := _build_ref_card(ref)) is not None]

        if not cards:
            return pn.pane.Markdown(
                "_CompositeView: all child views failed to load._",
                sizing_mode="stretch_width",
            )

        return pn.FlexBox(
            *cards,
            sizing_mode="stretch_width",
            styles={"gap": "1rem", "align-items": "flex-start"},
        )

    def on_mutation(self, record_id: Any, changes: dict[str, Any] | None) -> None:
        pass


# ---------------------------------------------------------------------------
# Factory for full-page composite dashboards
# ---------------------------------------------------------------------------

def build_composite_app(
    rows: list[list[Any]],
    title: str = "Dashboard",
    prefix: str = "",
) -> object:
    """
    Return a Panel app factory for a multi-model composite dashboard.

    Parameters
    ----------
    rows:    2-D list of ``ViewRef`` objects (or ``(model_name, view_name)``
             tuples).  Each inner list is one row of cards.

             * One item  → card spans full width.
             * Two+ items → cards sit side-by-side, wrapping on narrow screens.

    title:   Page title.
    prefix:  URL prefix (forwarded to child sidebar links).

    Example::

        from sqlmodel_ui.viewspec import ViewRef, ChartSpec
        from sqlmodel_ui.views.composite import build_composite_app

        dashboard_app = build_composite_app(
            rows=[
                [ViewRef(Server, view="table"), ViewRef(Incident, view="table")],
                [ViewRef(Metric, view="chart",
                         chart=ChartSpec(x="recorded_at", y="value",
                                         kind="area", group_by="name",
                                         date_range_filter=True,
                                         category_filter="name"))],
            ],
            title="Ops Dashboard",
        )
        add_applications({"/ui/dashboard": dashboard_app}, fastapi_app)
    """

    def app() -> object:
        import panel as pn
        from sqlmodel_ui.layout import build_nav_sidebar, build_page_header

        # ── KPI summary bar ──────────────────────────────────────────────
        kpi_pane = _build_kpi_pane(prefix)

        # ── Content rows ─────────────────────────────────────────────────
        content_rows: list[Any] = []
        for row in rows:
            cards = [c for ref in row if (c := _build_ref_card(ref)) is not None]
            if not cards:
                continue
            if len(cards) == 1:
                # Single card — fill the full width
                content_rows.append(cards[0])
            else:
                # Multiple cards — side-by-side, wrapping on narrow viewports
                content_rows.append(
                    pn.FlexBox(
                        *cards,
                        sizing_mode="stretch_width",
                        styles={"gap": "1rem", "align-items": "stretch"},
                    )
                )

        if not content_rows:
            content_rows = [
                pn.pane.Markdown(
                    "_Dashboard: no child views loaded._",
                    sizing_mode="stretch_width",
                )
            ]

        home_url = f"{prefix}/ui"
        return pn.template.FastListTemplate(
            title=f"{title} \u2014 sqlmodel-ui",
            site_url=home_url,
            main=[
                build_page_header(title),
                kpi_pane,
                *content_rows,
            ],
            sidebar=[build_nav_sidebar(prefix, home_url=home_url)],
            accent="#1a73e8",
        )

    return app


# ---------------------------------------------------------------------------
# KPI summary helper
# ---------------------------------------------------------------------------

def _build_kpi_pane(prefix: str) -> Any:
    """
    Return a Panel HTML pane showing live record counts for every registered
    model as clickable KPI cards.
    """
    import panel as pn
    from sqlmodel_ui import registry

    regs = registry.all_registrations()
    if not regs:
        return pn.pane.HTML("")

    accent = "#1a73e8"
    cards_html = ""
    for reg in regs:
        name = reg.meta.model_name
        label = name.replace("_", " ").title()
        url = f"{prefix}/ui/{name}"
        field_count = len(reg.meta.data_fields)
        try:
            from sqlmodel import Session
            from sqlmodel import select as _sel
            with Session(reg.engine) as session:
                count = len(session.exec(_sel(reg.model_class)).all())
        except Exception:
            count = "?"
        cards_html += (
            f'<a href="{url}" title="{field_count} fields" '
            f'style="display:flex;flex-direction:column;align-items:center;'
            f'justify-content:center;background:#fff;border:1px solid #dee2e6;'
            f'border-radius:8px;padding:.65rem 1.1rem;text-decoration:none;'
            f'color:inherit;min-width:100px;transition:border-color .15s,box-shadow .15s" '
            f'onmouseover="this.style.borderColor=\'{accent}\';'
            f'this.style.boxShadow=\'0 2px 8px rgba(26,115,232,.15)\'" '
            f'onmouseout="this.style.borderColor=\'#dee2e6\';'
            f'this.style.boxShadow=\'none\'">'
            f'<span style="font-size:1.45rem;font-weight:700;color:{accent};'
            f'line-height:1.1">{count}</span>'
            f'<span style="font-size:.68rem;color:#6c757d;text-transform:uppercase;'
            f'letter-spacing:.5px;margin-top:.2rem;white-space:nowrap">{label}</span>'
            f'</a>'
        )

    html = (
        f'<div style="display:flex;gap:.65rem;flex-wrap:wrap;'
        f'margin-bottom:1rem;padding:.65rem .75rem;background:#f8f9fa;'
        f'border-radius:8px;border:1px solid #e9ecef">{cards_html}</div>'
    )
    return pn.pane.HTML(html, sizing_mode="stretch_width")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _build_ref_card(ref: Any):
    """
    Build a ``pn.Card`` for one ``ViewRef`` (or ``(model_name, view)`` tuple).

    Returns None on failure so the composite can skip bad refs gracefully.
    Chart cards receive extra height so figures have room to render.
    Cards carry a ``flex`` CSS style so they participate in FlexBox layout.
    """
    import panel as pn

    # Normalise to (model_name, view_name, chart_spec, filters, limit)
    try:
        from sqlmodel_ui.viewspec import ViewRef
        if isinstance(ref, ViewRef):
            model_class = ref.model_class
            model_name = model_class.__name__.lower()
            view_name = ref.view
            chart_spec = ref.chart
            filters = ref.filters
            limit = ref.limit
        elif isinstance(ref, (list, tuple)) and len(ref) >= 2:
            model_name = str(ref[0]).lower()
            view_name = str(ref[1])
            chart_spec = None
            filters = {}
            limit = None
        else:
            return None
    except Exception:
        return None

    # Fetch data
    try:
        from sqlmodel_ui import registry
        from sqlmodel import Session, select

        reg = registry.get(model_name)
        engine = reg.engine
        meta = reg.meta
        view_spec = reg.view_spec

        with Session(engine) as session:
            records = session.exec(select(reg.model_class)).all()

        hidden = set(view_spec.hidden_fields)
        data = [
            {f.name: getattr(r, f.name) for f in meta.data_fields if f.name not in hidden}
            for r in records
        ]

        if limit:
            data = data[:limit]

        # Apply simple equality filters
        if filters:
            data = [
                row for row in data
                if all(str(row.get(k)) == str(v) for k, v in filters.items())
            ]

    except Exception as exc:
        return pn.Card(
            pn.pane.Alert(f"Error loading {model_name!r}: {exc}", alert_type="danger"),
            title=model_name.title(),
            sizing_mode="stretch_width",
            min_width=280,
            styles={"flex": "1 1 280px"},
        )

    # Render the appropriate view
    try:
        card_body = _render_ref_view(
            view_name, meta, view_spec, data, chart_spec
        )
    except Exception as exc:
        card_body = pn.pane.Alert(
            f"Error rendering {view_name!r} for {model_name!r}: {exc}",
            alert_type="warning",
        )

    label = model_name.replace("_", " ").title()
    is_chart = view_name == "chart"

    return pn.Card(
        card_body,
        title=f"{label} \u2014 {view_name}",
        sizing_mode="stretch_width",
        min_width=300,
        min_height=440 if is_chart else 300,
        # flex: grow/shrink freely, collapse no smaller than min_width
        styles={"flex": "1 1 300px"},
    )


def _render_ref_view(view_name, meta, view_spec, data, chart_spec=None):
    """Dispatch to the correct view class and return a Panel object."""
    if view_name == "chart":
        from sqlmodel_ui.views.chart import ChartView
        specs = [chart_spec] if chart_spec else view_spec.charts
        cv = ChartView(meta, view_spec, chart_specs=specs)
        return cv.render(data)

    if view_name == "table":
        from sqlmodel_ui.views.table import TableView
        tv = TableView(meta, view_spec)
        return tv.render(data)

    # Fallback: simple Markdown summary
    import panel as pn
    return pn.pane.Markdown(
        f"_{len(data)} record(s)_", sizing_mode="stretch_width"
    )
