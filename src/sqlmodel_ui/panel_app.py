"""
panel_app.py — Panel server integration

Creates a Panel app factory per registered model and mounts them onto
the consumer's FastAPI app via panel.io.fastapi.add_applications().

Each model's app provides a full CRUD interface at /ui/{model_name}:
  Table view   — paginated, sortable, filterable
  Detail view  — single-record read, FK navigation links
  Create form  — "New Record" button
  Edit form    — row selection + "Edit" button
  Delete       — row selection + "Delete" button with inline confirmation

All views live inside a reactive pn.Column so navigation happens without
a page reload (Panel's reactive streaming model handles the diff).

QoL additions (Phase 8+):
  - Home page at {prefix}/ui listing all models with record counts
  - Sidebar uses build_nav_sidebar() with active model highlighted
  - site_url on FastListTemplate makes the brand title clickable → home
  - Data API link moved to the page header subtitle
"""
from __future__ import annotations

import logging
from typing import Callable

from panel.io.fastapi import add_applications

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Home page HTML template
# ---------------------------------------------------------------------------

_HOME_HTML_TEMPLATE = """\
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>sqlmodel-ui</title>
  <style>
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto,
                   "Helvetica Neue", Arial, sans-serif;
      background: #f8f9fa; color: #212529; min-height: 100vh;
    }}
    header {{
      background: {accent}; color: #fff;
      padding: 1.6rem 2.5rem;
    }}
    header h1 {{ font-size: 1.7rem; font-weight: 700; letter-spacing: -.3px; }}
    header p  {{ opacity: .85; font-size: .92rem; margin-top: .4rem; max-width: 560px; }}
    main {{
      max-width: 1000px; margin: 0 auto; padding: 2rem 1.5rem 3rem;
    }}
    h2 {{
      font-size: 1rem; font-weight: 600; color: #495057;
      text-transform: uppercase; letter-spacing: .6px;
      margin: 2rem 0 .8rem;
    }}
    h2:first-child {{ margin-top: 0; }}
    .empty {{ color: #6c757d; font-style: italic; }}
    /* ── Model grid ── */
    .grid {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
      gap: .9rem;
    }}
    .card {{
      background: #fff; border: 1px solid #dee2e6; border-radius: 8px;
      padding: 1.1rem 1.3rem .9rem; text-decoration: none; color: inherit;
      transition: border-color .15s, box-shadow .15s, transform .1s;
      display: block;
    }}
    .card:hover {{
      border-color: {accent};
      box-shadow: 0 2px 10px rgba(26,115,232,.12);
      transform: translateY(-2px);
    }}
    .card .model-name {{ font-size: .95rem; font-weight: 600; color: #212529; }}
    .card .meta {{
      font-size: .76rem; color: #6c757d; margin-top: .25rem;
      text-transform: uppercase; letter-spacing: .4px;
    }}
    .card .count {{
      font-size: 1.6rem; font-weight: 700; color: {accent};
      line-height: 1.2; margin: .3rem 0 .1rem;
    }}
    /* ── Link pills ── */
    .link-list {{ display: flex; flex-wrap: wrap; gap: .6rem; }}
    .link-pill {{
      display: inline-flex; align-items: center; gap: .35rem;
      background: #fff; border: 1px solid #dee2e6; border-radius: 6px;
      padding: .45rem .9rem; font-size: .85rem; text-decoration: none;
      color: {accent}; font-weight: 500;
      transition: background .12s, border-color .12s;
    }}
    .link-pill:hover {{ background: #e8f0fe; border-color: {accent}; }}
    footer {{
      text-align: center; padding: 1.2rem; font-size: .78rem;
      color: #adb5bd; border-top: 1px solid #e9ecef; margin-top: 2rem;
    }}
  </style>
</head>
<body>

<header>
  <h1>sqlmodel-ui</h1>
  <p>Admin interface &mdash; select a model below to open its Panel UI.</p>
</header>

<main>
  <h2>Models</h2>
  {model_section}

  <h2>Developer Tools</h2>
  <div class="link-list">
    <a href="/docs" class="link-pill">&#128196; OpenAPI / Swagger UI</a>
    <a href="{prefix}/api/ui/" class="link-pill">&#128266; Data API</a>
  </div>
</main>

<footer>sqlmodel-ui &nbsp;&middot;&nbsp; FastAPI + SQLModel + Panel</footer>

</body>
</html>
"""


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------

def make_panel_app(model_name: str, prefix: str = "") -> Callable:
    """
    Return a Panel app factory for *model_name*.

    The returned callable is invoked once per browser connection so every
    session gets its own isolated document and Python state.
    """

    def app() -> object:
        import panel as pn
        from sqlmodel import Session, select

        from sqlmodel_ui import events, registry
        from sqlmodel_ui.layout import build_nav_sidebar, build_page_header
        from sqlmodel_ui.views.detail import DetailView
        from sqlmodel_ui.views.form import FormView
        from sqlmodel_ui.views.table import TableView

        try:
            reg = registry.get(model_name)
        except KeyError as exc:
            return pn.pane.Alert(str(exc), alert_type="danger")

        meta = reg.meta
        view_spec = reg.view_spec
        engine = reg.engine
        pk_field = meta.primary_key_field

        # ------------------------------------------------------------------
        # Data helpers
        # ------------------------------------------------------------------

        def fetch_data() -> list[dict]:
            with Session(engine) as session:
                records = session.exec(select(reg.model_class)).all()
            hidden = set(view_spec.hidden_fields)
            return [
                {
                    f.name: getattr(r, f.name)
                    for f in meta.data_fields
                    if f.name not in hidden
                }
                for r in records
            ]

        def fetch_record(record_id) -> dict | None:
            with Session(engine) as session:
                record = session.get(reg.model_class, record_id)
            if record is None:
                return None
            hidden = set(view_spec.hidden_fields)
            return {
                f.name: getattr(record, f.name)
                for f in meta.data_fields
                if f.name not in hidden
            }

        # ------------------------------------------------------------------
        # Mutable state — dict so all closures share one object
        # ------------------------------------------------------------------
        _state: dict = {"selected_id": None}

        # ------------------------------------------------------------------
        # Notification bar (always in layout, toggled visible)
        # ------------------------------------------------------------------
        notif = pn.pane.Alert(
            "", alert_type="success", visible=False, sizing_mode="stretch_width"
        )

        def show_notif(msg: str, alert_type: str = "success") -> None:
            notif.alert_type = alert_type
            notif.object = msg
            notif.visible = True

        def hide_notif() -> None:
            notif.visible = False

        # ------------------------------------------------------------------
        # Action toolbar — shared across all table renders
        # ------------------------------------------------------------------
        new_btn = pn.widgets.Button(
            name="+ New Record", button_type="primary", width=140
        )
        view_btn = pn.widgets.Button(name="View", width=90, disabled=True)
        edit_btn = pn.widgets.Button(
            name="Edit", button_type="default", width=90, disabled=True
        )
        delete_btn = pn.widgets.Button(
            name="Delete", button_type="danger", width=90, disabled=True
        )
        action_toolbar = pn.Row(
            new_btn, view_btn, edit_btn, delete_btn, margin=(0, 0, 10, 0)
        )

        def _enable_row_btns(enabled: bool) -> None:
            view_btn.disabled = not enabled
            edit_btn.disabled = not enabled
            delete_btn.disabled = not enabled

        # ------------------------------------------------------------------
        # Mutable content area — swapped on every view transition
        # ------------------------------------------------------------------
        content = pn.Column(sizing_mode="stretch_width")

        # ------------------------------------------------------------------
        # Table view
        # ------------------------------------------------------------------

        def build_table_widget():
            data = fetch_data()
            tv = TableView(meta, view_spec)
            widget = tv.render(data)

            def on_sel(event):
                sel = widget.selection
                if sel and not widget.value.empty:
                    idx = sel[0]
                    if idx < len(widget.value):
                        _state["selected_id"] = widget.value.iloc[idx][pk_field]
                        _enable_row_btns(True)
                        return
                _state["selected_id"] = None
                _enable_row_btns(False)

            widget.param.watch(on_sel, "selection")
            return widget

        def show_table(
            message: str | None = None, msg_type: str = "success"
        ) -> None:
            _state["selected_id"] = None
            _enable_row_btns(False)

            table_widget = build_table_widget()
            inner: list = [action_toolbar]

            if view_spec.bulk_actions:
                from sqlmodel_ui.widgets.bulk_actions import build_bulk_toolbar
                inner.append(
                    build_bulk_toolbar(
                        view_spec.bulk_actions,
                        table_widget,
                        engine,
                        reg.model_class,
                        pk_field,
                        on_complete=lambda msg: show_table(msg),
                    )
                )

            # Search bar — full-text substring across all string columns
            from sqlmodel_ui.widgets.search import build_search_widget
            import pandas as pd
            full_df_fn = lambda: pd.DataFrame(fetch_data())  # noqa: E731
            search_bar = build_search_widget(
                meta=meta,
                view_spec=view_spec,
                table_widget=table_widget,
                full_df_fn=full_df_fn,
            )
            if search_bar.objects:
                inner.append(search_bar)

            # Filter bar — build after table_widget so it can reference it
            from sqlmodel_ui.widgets.filters import build_filter_bar
            filter_bar = build_filter_bar(
                meta=meta,
                view_spec=view_spec,
                table_widget=table_widget,
                full_df_fn=full_df_fn,
            )
            if filter_bar.objects:   # only add if there are controls
                inner.append(filter_bar)

            inner.append(table_widget)
            content.objects = inner

            if message:
                show_notif(message, msg_type)
            else:
                hide_notif()

        # ------------------------------------------------------------------
        # Form view (create / edit)
        # ------------------------------------------------------------------

        def show_form(record_id=None) -> None:
            form_data: list = []
            if record_id is not None:
                rec = fetch_record(record_id)
                if rec:
                    form_data = [rec]

            fv = FormView(meta, view_spec)
            fv._engine = engine
            fv._on_success = lambda rid, mode: show_table(
                f"Record {'created' if mode == 'create' else 'updated'} successfully."
            )
            fv._on_cancel = lambda: show_table()

            hide_notif()
            content.objects = [fv.render(form_data)]

        # ------------------------------------------------------------------
        # Detail view
        # ------------------------------------------------------------------

        def show_detail(record_id) -> None:
            rec = fetch_record(record_id)
            if rec is None:
                show_table("Record not found.", "danger")
                return

            dv = DetailView(meta, view_spec)
            dv._prefix = prefix
            dv._on_back = lambda: show_table()
            dv._on_edit = lambda rid: show_form(rid)
            dv._on_delete = lambda rid: show_delete_confirm(rid)

            hide_notif()
            content.objects = [dv.render([rec])]

        # ------------------------------------------------------------------
        # Delete confirmation (inline — no modal required)
        # ------------------------------------------------------------------

        def show_delete_confirm(record_id) -> None:
            yes_btn = pn.widgets.Button(
                name="Yes, Delete", button_type="danger", width=130
            )
            no_btn = pn.widgets.Button(name="Cancel", width=100)

            confirm_panel = pn.Column(
                pn.pane.Alert(
                    "**Are you sure?** This record will be permanently deleted.",
                    alert_type="warning",
                    sizing_mode="stretch_width",
                ),
                pn.Row(yes_btn, no_btn),
                sizing_mode="stretch_width",
            )

            hide_notif()
            content.objects = [confirm_panel]

            def do_delete(event):
                try:
                    with Session(engine) as session:
                        record = session.get(reg.model_class, record_id)
                        if record:
                            events.fire(
                                reg.model_class, "on_before_delete", record, {}
                            )
                            session.delete(record)
                            session.commit()
                            events.fire(
                                reg.model_class, "on_after_delete", record, None
                            )
                    show_table("Record deleted successfully.")
                except Exception as exc:
                    show_table(f"Delete failed: {exc}", "danger")

            yes_btn.on_click(do_delete)
            no_btn.on_click(lambda e: show_table())

        # ------------------------------------------------------------------
        # Wire toolbar buttons
        # ------------------------------------------------------------------
        new_btn.on_click(lambda e: show_form(None))
        view_btn.on_click(lambda e: show_detail(_state["selected_id"]))
        edit_btn.on_click(lambda e: show_form(_state["selected_id"]))
        delete_btn.on_click(lambda e: show_delete_confirm(_state["selected_id"]))

        # ------------------------------------------------------------------
        # Initial render
        # ------------------------------------------------------------------
        show_table()

        # ------------------------------------------------------------------
        # Page template
        # ------------------------------------------------------------------
        title = meta.model_name.replace("_", " ").title()
        api_url = f"{prefix}/api/ui/{model_name}"
        home_url = f"{prefix}/ui"

        page_header = build_page_header(
            title,
            subtitle=f"[View API endpoint]({api_url})",
        )

        return pn.template.FastListTemplate(
            title=f"{title} \u2014 sqlmodel-ui",
            site_url=home_url,
            main=[page_header, notif, content],
            sidebar=[
                build_nav_sidebar(
                    prefix,
                    active_model=model_name,
                    home_url=home_url,
                )
            ],
            accent="#1a73e8",
        )

    return app


# ---------------------------------------------------------------------------
# Home page (HTML route at {prefix}/ui)
# ---------------------------------------------------------------------------

def _mount_ui_home(app, prefix: str = "") -> None:
    """
    Register GET {prefix}/ui — a styled HTML index page listing all models.

    Shows a card per registered model with a record count fetched live
    on each request. Links to each Panel UI view and to the OpenAPI docs.
    """
    from fastapi import Request
    from fastapi.responses import HTMLResponse
    from sqlmodel_ui import registry

    home_path = f"{prefix}/ui"

    @app.get(home_path, response_class=HTMLResponse, include_in_schema=False)
    async def _ui_home(request: Request) -> HTMLResponse:  # noqa: ARG001
        regs = registry.all_registrations()

        if not regs:
            model_section = '<p class="empty">No models registered.</p>'
        else:
            cards = ""
            for reg in regs:
                name = reg.meta.model_name
                label = name.replace("_", " ").title()
                url = f"{prefix}/ui/{name}"
                field_count = len(reg.meta.data_fields)

                # Live record count
                try:
                    from sqlmodel import Session, select as _select, func as _func
                    with Session(reg.engine) as session:
                        count = len(session.exec(_select(reg.model_class)).all())
                except Exception:
                    count = "?"

                cards += (
                    f'<a href="{url}" class="card">'
                    f'  <div class="model-name">{label}</div>'
                    f'  <div class="count">{count}</div>'
                    f'  <div class="meta">{field_count} fields</div>'
                    f'</a>\n'
                )
            model_section = f'<div class="grid">{cards}</div>'

        html = _HOME_HTML_TEMPLATE.format(
            accent="#1a73e8",
            prefix=prefix,
            model_section=model_section,
        )
        return HTMLResponse(content=html)

    logger.info("sqlmodel-ui: home page mounted at %s", home_path)


# ---------------------------------------------------------------------------
# Mounting helper
# ---------------------------------------------------------------------------

def mount_panel_apps(
    app,
    prefix: str = "",
    extra_apps: dict | None = None,
) -> None:
    """
    Mount a Panel app for every registered model onto *app* (FastAPI instance).

    Uses panel.io.fastapi.add_applications() (requires bokeh-fastapi).
    Adds per-model routes:
        GET /ui/{model_name}     — HTML page
        WS  /ui/{model_name}/ws — Bokeh WebSocket
    Plus shared static routes for Panel/Bokeh assets.

    Also mounts a home page at {prefix}/ui listing all registered models.

    Parameters
    ----------
    app:        FastAPI application instance.
    prefix:     URL prefix for all routes.
    extra_apps: Additional ``{path: factory}`` entries merged into the app
                map before calling ``add_applications()``.  Use this to
                mount composite dashboards or other custom Panel pages.
    """
    from sqlmodel_ui import registry

    regs = registry.all_registrations()
    if not regs and not extra_apps:
        logger.warning("sqlmodel-ui: mount() called with no registered models.")
        return

    # Mount the HTML home page at {prefix}/ui
    _mount_ui_home(app, prefix)

    apps: dict[str, Callable] = {}
    for reg in regs:
        path = f"{prefix}/ui/{reg.meta.model_name}"
        apps[path] = make_panel_app(reg.meta.model_name, prefix=prefix)
        logger.info("sqlmodel-ui: mounting Panel app at %s", path)

    if extra_apps:
        for path, factory in extra_apps.items():
            apps[path] = factory
            logger.info("sqlmodel-ui: mounting extra Panel app at %s", path)

    add_applications(apps, app)
