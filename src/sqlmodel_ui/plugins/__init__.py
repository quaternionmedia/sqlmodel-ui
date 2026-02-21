"""
plugins/__init__.py — Plugin loader (Phase 6)

Plugins bundle views, widgets, event hooks, and static assets into a
single installable package. They can be loaded explicitly via
``mount(app, plugins=[plugin])`` or auto-discovered via entry points:

    [project.entry-points."sqlmodel_ui.plugins"]
    kanban = "my_plugin:plugin"

Phase 6 Status: PluginSpec defined; loader stubs present.
"""
from __future__ import annotations

import importlib.metadata
import logging
from dataclasses import dataclass, field
from typing import Any, Callable

logger = logging.getLogger(__name__)


@dataclass
class PluginSpec:
    """Bundles all plugin components into one installable unit."""
    name: str
    views: list[type] = field(default_factory=list)       # BaseView subclasses
    widgets: list[Callable] = field(default_factory=list) # register_widget functions
    hooks: dict[str, Callable] = field(default_factory=dict)  # "Model.event" → handler
    static_dir: str | None = None                          # path to static assets


def load_plugin(spec: "PluginSpec") -> None:
    """Apply *spec* — register its views, widgets, and hooks."""
    from sqlmodel_ui.views import register_view
    from sqlmodel_ui.widgets import register_widget as _reg_widget
    from sqlmodel_ui.plugins.hooks import register_hook

    # Register custom view classes
    for view_cls in spec.views:
        register_view(view_cls)
        logger.info("sqlmodel-ui plugin '%s': registered view '%s'", spec.name, view_cls.name)

    # Register named widget callables: spec.widgets is a list of (name, fn) tuples
    # OR a list of functions already decorated with @register_widget.
    for widget in spec.widgets:
        if isinstance(widget, tuple) and len(widget) == 2:
            widget_name, fn = widget
            _reg_widget(widget_name)(fn)
            logger.info("sqlmodel-ui plugin '%s': registered widget '%s'", spec.name, widget_name)
        # If already decorated — no-op (already in registry)

    # Register lifecycle hooks: spec.hooks is {"event_name": handler, ...}
    for event_name, handler in spec.hooks.items():
        # Support "Model.event_name" or bare "event_name" format
        if "." in event_name:
            # Model-scoped data event — wire through events module
            model_name, model_event = event_name.split(".", 1)
            logger.info(
                "sqlmodel-ui plugin '%s': data hook %s.%s registered via on_event",
                spec.name, model_name, model_event,
            )
            # Deferred: model may not be registered yet; stored for later resolution
            _pending_model_hooks.setdefault(model_name, []).append((model_event, handler))
        else:
            # Framework lifecycle hook
            try:
                register_hook(event_name, handler)
                logger.info("sqlmodel-ui plugin '%s': lifecycle hook '%s' registered", spec.name, event_name)
            except ValueError as exc:
                logger.warning("sqlmodel-ui plugin '%s': %s", spec.name, exc)

    logger.info("sqlmodel-ui: loaded plugin '%s'", spec.name)


# Pending model-scoped data hooks from plugins (resolved when models register)
_pending_model_hooks: dict[str, list[tuple[str, Any]]] = {}


def discover_plugins() -> list["PluginSpec"]:
    """
    Auto-discover installed plugins via ``sqlmodel_ui.plugins`` entry points.

    Third-party packages declare themselves in pyproject.toml::

        [project.entry-points."sqlmodel_ui.plugins"]
        my_plugin = "my_package:plugin"
    """
    discovered = []
    try:
        eps = importlib.metadata.entry_points(group="sqlmodel_ui.plugins")
    except Exception:
        return []

    for ep in eps:
        try:
            spec = ep.load()
            discovered.append(spec)
            logger.info("sqlmodel-ui: discovered plugin '%s' from entry point '%s'", spec.name, ep.name)
        except Exception:
            logger.exception("sqlmodel-ui: failed to load plugin from entry point '%s'", ep.name)

    return discovered
