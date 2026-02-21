"""
tests/test_phase6.py — Phase 6: Modularity & Plugin System

Tests cover:
  - Widget registry: register_widget, get_widget, render_field
  - View registry: register_view, get_view, resolve_views
  - PluginSpec / load_plugin: views, widgets, lifecycle hooks, data hooks
  - Lifecycle hooks: on_register fires on registry.add(), on_mount fires on mount()
  - discover_plugins: graceful no-op when no entry points present
"""
from __future__ import annotations

import pytest
from sqlmodel import Field, SQLModel

from sqlmodel_ui import PluginSpec, register_hook, register_view, register_widget
from sqlmodel_ui.plugins import load_plugin
from sqlmodel_ui.plugins.hooks import _hooks, fire_hook, register_hook
from sqlmodel_ui.views import _REGISTRY, get_view, register_view, resolve_views
from sqlmodel_ui.views.base import BaseView
from sqlmodel_ui.widgets import _WIDGET_REGISTRY, get_widget, register_widget, render_field


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _clean_registries():
    """Restore widget + view + hook registries between tests."""
    original_widgets = dict(_WIDGET_REGISTRY)
    original_views = dict(_REGISTRY)
    original_hooks = {k: list(v) for k, v in _hooks.items()}
    yield
    _WIDGET_REGISTRY.clear()
    _WIDGET_REGISTRY.update(original_widgets)
    _REGISTRY.clear()
    _REGISTRY.update(original_views)
    _hooks.clear()
    _hooks.update(original_hooks)


# ---------------------------------------------------------------------------
# Widget registry
# ---------------------------------------------------------------------------

class TestWidgetRegistry:
    def test_register_and_retrieve(self):
        @register_widget("test_badge")
        def my_badge(value, meta):
            return f"<badge>{value}</badge>"

        fn = get_widget("test_badge")
        assert fn("active", None) == "<badge>active</badge>"

    def test_get_unknown_widget_raises_keyerror(self):
        with pytest.raises(KeyError, match="not registered"):
            get_widget("no_such_widget")

    def test_render_field_falls_back_on_missing(self):
        import panel as pn
        result = render_field("nonexistent_widget", "hello", None)
        # Falls back to a Panel pane displaying the string
        assert result is not None

    def test_render_field_calls_registered_widget(self):
        @register_widget("upper_case")
        def upper(value, meta):
            return value.upper()

        result = render_field("upper_case", "hello", None)
        assert result == "HELLO"

    def test_register_overwrites_previous(self):
        @register_widget("dup_widget")
        def v1(value, meta):
            return "v1"

        @register_widget("dup_widget")
        def v2(value, meta):
            return "v2"

        assert get_widget("dup_widget")(None, None) == "v2"

    def test_builtin_status_badge_present(self):
        # status_badge is auto-registered on import
        fn = get_widget("status_badge")
        assert callable(fn)


# ---------------------------------------------------------------------------
# View registry
# ---------------------------------------------------------------------------

class _DummyView(BaseView):
    name = "dummy"

    def render(self, data):
        return None

    def on_mutation(self, record_id, changes):
        pass


class TestViewRegistry:
    def test_register_and_retrieve_by_name(self, engine):
        from tests.conftest import Server
        from sqlmodel_ui import registry as _reg
        _reg.add(Server, engine)
        meta = _reg.get("server").meta

        register_view(_DummyView)
        view = get_view("dummy", meta, None)
        assert isinstance(view, _DummyView)

    def test_register_view_without_name_raises(self):
        class Unnamed(BaseView):
            name = ""
            def render(self, data): ...
            def on_mutation(self, rid, ch): ...

        with pytest.raises(ValueError, match="name"):
            register_view(Unnamed)

    def test_get_unknown_view_raises_keyerror(self, engine):
        from tests.conftest import Server
        from sqlmodel_ui import registry as _reg
        _reg.add(Server, engine)
        meta = _reg.get("server").meta

        with pytest.raises(KeyError, match="Unknown view"):
            get_view("definitely_not_a_view", meta, None)

    def test_builtin_views_present(self):
        for name in ("table", "form", "detail", "chart"):
            assert name in _REGISTRY

    def test_resolve_views_from_string(self, engine):
        from tests.conftest import Server
        from sqlmodel_ui import registry as _reg
        from sqlmodel_ui.viewspec import ViewSpec
        _reg.add(Server, engine)
        meta = _reg.get("server").meta

        spec = ViewSpec(views=["table"])
        views = resolve_views(spec, meta)
        assert len(views) == 1
        assert views[0].name == "table"

    def test_resolve_views_from_instance(self, engine):
        from tests.conftest import Server
        from sqlmodel_ui import registry as _reg
        from sqlmodel_ui.viewspec import ViewSpec
        _reg.add(Server, engine)
        meta = _reg.get("server").meta

        register_view(_DummyView)
        instance = _DummyView(meta)
        spec = ViewSpec(views=[instance])
        views = resolve_views(spec, meta)
        assert views[0] is instance

    def test_resolve_views_invalid_raises(self, engine):
        from tests.conftest import Server
        from sqlmodel_ui import registry as _reg
        from sqlmodel_ui.viewspec import ViewSpec
        _reg.add(Server, engine)
        meta = _reg.get("server").meta

        spec = ViewSpec(views=[42])  # invalid
        with pytest.raises(TypeError, match="Invalid view specification"):
            resolve_views(spec, meta)


# ---------------------------------------------------------------------------
# Lifecycle hooks
# ---------------------------------------------------------------------------

class TestLifecycleHooks:
    def test_register_and_fire_on_mount(self):
        fired = []

        register_hook("on_mount", lambda **kw: fired.append(kw))
        fire_hook("on_mount", app="fake_app")

        assert len(fired) == 1
        assert fired[0]["app"] == "fake_app"

    def test_register_and_fire_on_register(self):
        fired = []

        register_hook("on_register", lambda **kw: fired.append(kw))
        fire_hook("on_register", model_class=object, registration=None)

        assert len(fired) == 1
        assert fired[0]["model_class"] is object

    def test_unknown_hook_raises(self):
        with pytest.raises(ValueError, match="Unknown lifecycle hook"):
            register_hook("on_explode", lambda: None)

    def test_hook_exception_is_swallowed(self):
        def bad_hook(**kw):
            raise RuntimeError("hook exploded")

        register_hook("on_mount", bad_hook)
        # Should not raise
        fire_hook("on_mount", app=None)

    def test_on_register_fired_by_registry_add(self, engine):
        from sqlmodel_ui import registry as _reg
        from tests.conftest import Server

        fired = []
        register_hook("on_register", lambda **kw: fired.append(kw["model_class"]))

        _reg.add(Server, engine)
        assert Server in fired

    def test_on_mount_fired_by_mount(self, engine):
        from fastapi import FastAPI
        from sqlmodel_ui import mount, register
        from tests.conftest import Server

        fired = []
        register_hook("on_mount", lambda **kw: fired.append(True))

        register(Server, engine=engine)
        mount(FastAPI())

        assert fired


# ---------------------------------------------------------------------------
# PluginSpec / load_plugin
# ---------------------------------------------------------------------------

class TestPluginSystem:
    def test_load_plugin_registers_view(self, engine):
        from sqlmodel_ui import registry as _reg
        from tests.conftest import Server
        _reg.add(Server, engine)
        meta = _reg.get("server").meta

        plugin = PluginSpec(name="test_plugin", views=[_DummyView])
        load_plugin(plugin)

        view = get_view("dummy", meta, None)
        assert isinstance(view, _DummyView)

    def test_load_plugin_registers_named_widget(self):
        def my_fn(value, meta):
            return f"[{value}]"

        plugin = PluginSpec(
            name="widget_plugin",
            widgets=[("bracketed", my_fn)],
        )
        load_plugin(plugin)

        fn = get_widget("bracketed")
        assert fn("x", None) == "[x]"

    def test_load_plugin_registers_lifecycle_hook(self):
        fired = []
        plugin = PluginSpec(
            name="hook_plugin",
            hooks={"on_mount": lambda **kw: fired.append(True)},
        )
        load_plugin(plugin)
        fire_hook("on_mount", app=None)
        assert fired

    def test_load_plugin_registers_model_data_hook(self, engine):
        from sqlmodel_ui import registry as _reg
        from sqlmodel_ui import events as _events
        from tests.conftest import Server

        calls = []

        plugin = PluginSpec(
            name="data_hook_plugin",
            hooks={"server.on_after_update": lambda record, changes: calls.append(changes)},
        )
        load_plugin(plugin)

        # Registering the model should flush pending hooks
        _reg.add(Server, engine)

        _events.fire(Server, "on_after_update", None, {"status": "maintenance"})
        assert calls == [{"status": "maintenance"}]

    def test_load_plugin_with_empty_spec(self):
        plugin = PluginSpec(name="empty_plugin")
        load_plugin(plugin)  # should not raise


# ---------------------------------------------------------------------------
# discover_plugins — graceful no-op
# ---------------------------------------------------------------------------

class TestDiscoverPlugins:
    def test_discover_returns_list(self):
        from sqlmodel_ui.plugins import discover_plugins
        result = discover_plugins()
        assert isinstance(result, list)
        # In dev install there are no sqlmodel_ui.plugins entry points registered
