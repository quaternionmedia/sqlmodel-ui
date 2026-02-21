"""
views/__init__.py — View registry

Maps view name strings to view classes. Third-party views are added
via the plugin system or by passing a class instance directly to ViewSpec.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from sqlmodel_ui.views.base import BaseView
from sqlmodel_ui.views.chart import ChartView
from sqlmodel_ui.views.composite import CompositeView
from sqlmodel_ui.views.detail import DetailView
from sqlmodel_ui.views.form import FormView
from sqlmodel_ui.views.table import TableView

if TYPE_CHECKING:
    from sqlmodel_ui.bridge import ModelMeta
    from sqlmodel_ui.viewspec import ViewSpec

# Built-in registry: name → class
_REGISTRY: dict[str, type[BaseView]] = {
    "table": TableView,
    "form": FormView,
    "detail": DetailView,
    "chart": ChartView,
    "composite": CompositeView,
}


def register_view(view_class: type[BaseView]) -> None:
    """Register a custom view class under its ``name`` attribute."""
    if not hasattr(view_class, "name") or not view_class.name:
        raise ValueError(
            f"View class '{view_class.__name__}' must define a non-empty 'name' attribute."
        )
    _REGISTRY[view_class.name] = view_class


def get_view(name: str, meta: "ModelMeta", view_spec: "ViewSpec") -> BaseView:
    """
    Instantiate a view by name string.

    Raises ``KeyError`` with a helpful message if the name is unknown.
    """
    if name not in _REGISTRY:
        available = ", ".join(sorted(_REGISTRY.keys()))
        raise KeyError(
            f"Unknown view '{name}'. Available views: {available}. "
            "Register custom views with sqlmodel_ui.views.register_view()."
        )
    cls = _REGISTRY[name]
    # All built-in views accept (meta, view_spec); custom views may not
    try:
        return cls(meta, view_spec)
    except TypeError:
        return cls(meta)


def resolve_views(
    view_spec: "ViewSpec",
    meta: "ModelMeta",
) -> list[BaseView]:
    """
    Resolve the ``views`` list from a ViewSpec into concrete BaseView instances.

    Accepts strings (looked up in registry) and BaseView instances (used as-is).
    """
    instances: list[BaseView] = []
    for v in view_spec.views:
        if isinstance(v, str):
            instances.append(get_view(v, meta, view_spec))
        elif isinstance(v, BaseView):
            instances.append(v)
        elif isinstance(v, type) and issubclass(v, BaseView):
            instances.append(v(meta))
        else:
            raise TypeError(
                f"Invalid view specification: {v!r}. "
                "Expected a view name string or a BaseView instance/subclass."
            )
    return instances


__all__ = [
    "BaseView",
    "TableView",
    "FormView",
    "DetailView",
    "ChartView",
    "CompositeView",
    "register_view",
    "get_view",
    "resolve_views",
]
