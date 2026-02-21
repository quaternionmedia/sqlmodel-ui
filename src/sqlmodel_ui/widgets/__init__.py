"""
widgets/__init__.py — Widget registry

Maps widget name strings to field-level renderer functions.
Consumers override how any field type is displayed by registering
a custom widget under a name and referencing it in ViewSpec.field_widgets.

Example::

    from sqlmodel_ui.widgets import register_widget

    @register_widget("status_badge")
    def my_badge(value, meta):
        import panel as pn
        return pn.pane.HTML(f'<span class="badge">{value}</span>')
"""
from __future__ import annotations

from typing import Any, Callable

from sqlmodel_ui.bridge import FieldMeta

# Registry: name → callable(value, field_meta) → Panel Viewable
_WIDGET_REGISTRY: dict[str, Callable] = {}


def register_widget(name: str) -> Callable:
    """Decorator — register a field-level renderer under *name*."""
    def decorator(func: Callable) -> Callable:
        _WIDGET_REGISTRY[name] = func
        return func
    return decorator


def get_widget(name: str) -> Callable:
    """Retrieve a registered widget by name. Raises ``KeyError`` if not found."""
    if name not in _WIDGET_REGISTRY:
        available = ", ".join(sorted(_WIDGET_REGISTRY.keys())) or "(none)"
        raise KeyError(
            f"Widget '{name}' not registered. "
            f"Available widgets: {available}. "
            "Register custom widgets with sqlmodel_ui.widgets.register_widget()."
        )
    return _WIDGET_REGISTRY[name]


def render_field(
    name: str, value: Any, field_meta: FieldMeta
) -> Any:
    """
    Render *value* using the widget registered under *name*.
    Falls back to a plain text pane if the widget raises.
    """
    import panel as pn
    try:
        widget_fn = get_widget(name)
        return widget_fn(value, field_meta)
    except KeyError:
        return pn.pane.Str(str(value))


# Import built-in widgets so they self-register
from sqlmodel_ui.widgets import status_badge as _sb  # noqa: E402, F401
