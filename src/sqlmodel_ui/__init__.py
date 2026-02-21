"""
sqlmodel_ui — Public API surface

The entire public interface for consumer codebases is:

    from sqlmodel_ui import register, mount
    from sqlmodel_ui import ViewSpec, ChartSpec, DashboardSpec, ViewRef
    from sqlmodel_ui import SyncMode, ConflictPolicy
    from sqlmodel_ui import on_event, notify
    from sqlmodel_ui import register_view, register_widget, register_hook  # Phase 6

Everything else is an implementation detail.
"""
from __future__ import annotations

# Re-export configuration objects so consumers only need one import
from sqlmodel_ui.viewspec import (
    ChartSpec,
    ConflictPolicy,
    DashboardSpec,
    SyncMode,
    ViewRef,
    ViewSpec,
)

# Re-export plugin/extension helpers (Phase 6)
from sqlmodel_ui.views import register_view
from sqlmodel_ui.widgets import register_widget
from sqlmodel_ui.plugins.hooks import register_hook
from sqlmodel_ui.plugins import PluginSpec

__all__ = [
    # Core
    "register",
    "mount",
    # Config objects
    "ViewSpec",
    "ChartSpec",
    "DashboardSpec",
    "ViewRef",
    "SyncMode",
    "ConflictPolicy",
    # Event system
    "on_event",
    "notify",
    # Extension / plugin system (Phase 6)
    "register_view",
    "register_widget",
    "register_hook",
    "PluginSpec",
]

__version__ = "0.1.0"


# ---------------------------------------------------------------------------
# register()
# ---------------------------------------------------------------------------

def register(
    model_class: type,
    *,
    engine,
    view=None,
) -> None:
    """
    Register a SQLModel class with sqlmodel-ui.

    Parameters
    ----------
    model_class:
        Any SQLModel subclass with ``table=True``.
    engine:
        The SQLAlchemy engine to use for database operations.
    view:
        Optional :class:`ViewSpec` to customise the generated UI.
        Pass a callable ``(request) -> ViewSpec`` for dynamic
        per-request configuration (e.g. field-level permissions).

    Example
    -------
    >>> from sqlmodel_ui import register, ViewSpec
    >>> register(Server, engine=engine)
    >>> register(Server, engine=engine, view=ViewSpec(hidden_fields=["token"]))
    """
    from sqlmodel_ui import registry as _registry
    _registry.add(model_class, engine, view)


# ---------------------------------------------------------------------------
# mount()
# ---------------------------------------------------------------------------

def mount(
    app,
    *,
    prefix: str = "",
    plugins: list | None = None,
    dashboards: list["DashboardSpec"] | None = None,
    extra_apps: dict | None = None,
) -> None:
    """
    Attach sqlmodel-ui routes and Panel apps to an existing FastAPI application.

    This is the only function that touches *app*. It adds:
      - ``{prefix}/api/ui/*``   — data API endpoints
      - ``{prefix}/ui/*``       — Panel UI apps
      - ``{prefix}/ws/ui/*``    — WebSocket sync endpoints (Phase 3)

    No existing routes are modified.

    Parameters
    ----------
    app:
        Your existing ``fastapi.FastAPI`` instance.
    prefix:
        Optional URL prefix for all sqlmodel-ui routes (e.g. ``"/admin"``).
    plugins:
        List of :class:`PluginSpec` objects (Phase 6).
    dashboards:
        List of :class:`DashboardSpec` objects for composite dashboards (Phase 5).
    extra_apps:
        Additional Panel app factories to mount alongside the auto-generated
        model apps.  Keys are URL paths; values are callables that return a
        Panel viewable.  Example::

            extra_apps={"/ui/dashboard": build_composite_app(...)}

    Example
    -------
    >>> from sqlmodel_ui import mount
    >>> mount(app)
    >>> mount(app, prefix="/admin/ui")
    """
    # Auto-discover installed plugins (entry-point based), then load explicit ones
    from sqlmodel_ui.plugins import discover_plugins
    _load_plugins(discover_plugins())
    if plugins:
        _load_plugins(plugins)

    # Add data API routes
    from sqlmodel_ui.router import build_api_router
    api_router = build_api_router(prefix=prefix)
    app.include_router(api_router)

    # Add WebSocket sync routes
    from sqlmodel_ui.router import build_ws_router
    ws_router = build_ws_router(prefix=prefix)
    app.include_router(ws_router)

    # Mount Panel UI apps for each registered model (plus any extra_apps)
    from sqlmodel_ui.panel_app import mount_panel_apps
    mount_panel_apps(app, prefix=prefix, extra_apps=extra_apps)

    # Phase 5: mount dashboard pages
    if dashboards:
        _mount_dashboards(app, dashboards, prefix)

    # Fire on_mount lifecycle hook
    try:
        from sqlmodel_ui.plugins.hooks import fire_hook
        fire_hook("on_mount", app=app)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# on_event()
# ---------------------------------------------------------------------------

def on_event(model_class: type, event: str):
    """
    Decorator — register a lifecycle event hook for *model_class*.

    Built-in events:
        on_before_create, on_after_create
        on_before_update, on_after_update
        on_before_delete, on_after_delete

    The decorated function receives ``(record, changes)`` where *changes*
    is a dict of field-level changes (or ``None`` for deletions).

    Example
    -------
    >>> @on_event(Server, "on_after_update")
    ... def alert_on_status_change(record, changes):
    ...     if "status" in changes:
    ...         send_alert(record.hostname)
    """
    from sqlmodel_ui import events as _events
    return _events.on_event(model_class, event)


# ---------------------------------------------------------------------------
# notify()
# ---------------------------------------------------------------------------

def notify(model_class: type, record_ids) -> None:
    """
    Inform sqlmodel-ui that records have been externally modified.

    Use this when you write to the database outside of sqlmodel-ui's API
    (direct SQL, Ansible, migration scripts, etc.). All connected
    browsers will refresh the affected rows.

    Parameters
    ----------
    model_class:
        The model whose records changed.
    record_ids:
        A single record ID or a list of IDs.

    Example
    -------
    >>> from sqlmodel_ui import notify
    >>> notify(Server, server.id)
    >>> notify(Server, [1, 2, 3])
    """
    from sqlmodel_ui import events as _events
    if not isinstance(record_ids, (list, tuple)):
        record_ids = [record_ids]
    _events.notify(model_class, record_ids)

    # If called from an async context (e.g. a FastAPI endpoint), schedule an
    # immediate WS push rather than waiting for the next poll tick.
    model_name = model_class.__name__.lower()
    try:
        import asyncio
        from sqlmodel_ui import sync as _sync
        loop = asyncio.get_running_loop()
        loop.create_task(_sync._push_pending_notifications(model_name))
    except RuntimeError:
        pass  # not in an async context — poll loop will pick it up


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _load_plugins(plugins: list) -> None:
    """Load and apply a list of PluginSpec objects (Phase 6)."""
    try:
        from sqlmodel_ui.plugins import load_plugin
        for plugin in plugins:
            load_plugin(plugin)
    except ImportError:
        pass


def _mount_dashboards(app, dashboards: list, prefix: str) -> None:
    """Mount composite dashboard pages (Phase 5)."""
    # Stub: dashboards will be implemented in Phase 5
    pass
