"""
registry.py — Central model registry

Stores all registered models, engines, and ViewSpecs. Acts as the
single source of truth consumed by router.py, panel_app.py, and sync.py.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from sqlalchemy import Engine

from sqlmodel_ui.bridge import ModelMeta, build_model_meta
from sqlmodel_ui.viewspec import ViewSpec


@dataclass
class ModelRegistration:
    """Everything sqlmodel-ui knows about a registered model."""
    model_class: type
    engine: Engine
    meta: ModelMeta
    view_spec: ViewSpec
    # view_spec may also be a callable(request) -> ViewSpec for dynamic perms
    view_spec_factory: Callable | None = None


# Module-level singleton
_registrations: dict[str, ModelRegistration] = {}   # keyed by model_name


def add(
    model_class: type,
    engine: Engine,
    view_spec: ViewSpec | Callable | None = None,
) -> ModelRegistration:
    """
    Introspect *model_class* and add it to the registry.

    If *view_spec* is a callable it will be invoked per-request to produce a
    dynamic ViewSpec (e.g. for field-level permissions).
    """
    meta = build_model_meta(model_class)
    model_name = meta.model_name

    factory = None
    if callable(view_spec) and not isinstance(view_spec, ViewSpec):
        factory = view_spec
        resolved_spec = ViewSpec()
    else:
        resolved_spec = view_spec or ViewSpec()

    reg = ModelRegistration(
        model_class=model_class,
        engine=engine,
        meta=meta,
        view_spec=resolved_spec,
        view_spec_factory=factory,
    )
    _registrations[model_name] = reg

    # Fire lifecycle hook — plugins may listen to on_register
    try:
        from sqlmodel_ui.plugins.hooks import fire_hook
        fire_hook("on_register", model_class=model_class, registration=reg)
    except Exception:
        pass

    # Flush any plugin data-event hooks that were registered before this model
    try:
        from sqlmodel_ui.plugins import _pending_model_hooks
        from sqlmodel_ui import events as _events
        pending = _pending_model_hooks.pop(model_name, [])
        for model_event, handler in pending:
            _events._handlers[model_class][model_event].append(handler)
    except Exception:
        pass

    return reg


def get(model_name: str) -> ModelRegistration:
    """Retrieve a registration by model name. Raises KeyError if not found."""
    if model_name not in _registrations:
        registered = ", ".join(sorted(_registrations.keys())) or "(none)"
        raise KeyError(
            f"Model '{model_name}' is not registered. "
            f"Registered models: {registered}. "
            "Call sqlmodel_ui.register(YourModel, engine=engine) first."
        )
    return _registrations[model_name]


def all_registrations() -> list[ModelRegistration]:
    return list(_registrations.values())


def clear() -> None:
    """Clear all registrations (mainly for testing)."""
    _registrations.clear()
