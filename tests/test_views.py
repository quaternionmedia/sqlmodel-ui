"""
tests/test_views.py — Unit tests for FormView and DetailView.

These tests exercise pure-Python logic (field visibility, widget type
selection, FK link generation) without requiring a running Panel server.
Panel widgets can be instantiated headlessly; interactive callbacks are not
tested here.
"""
from __future__ import annotations

import datetime

import pytest
from sqlmodel import Field, SQLModel

from sqlmodel_ui.bridge import FieldMeta, ModelMeta, build_model_meta
from sqlmodel_ui.viewspec import ViewSpec


# ---------------------------------------------------------------------------
# Minimal models for these tests
# ---------------------------------------------------------------------------

class Widget(SQLModel, table=True):
    __table_args__ = {"extend_existing": True}
    id: int | None = Field(default=None, primary_key=True)
    name: str
    quantity: int = 0
    price: float = 0.0
    active: bool = True
    notes: str | None = None


class WidgetTag(SQLModel, table=True):
    __table_args__ = {"extend_existing": True}
    id: int | None = Field(default=None, primary_key=True)
    widget_id: int = Field(foreign_key="widget.id")
    label: str


# ---------------------------------------------------------------------------
# FormView — _visible_fields
# ---------------------------------------------------------------------------

class TestFormViewVisibleFields:
    def _make_form(self, view_spec=None):
        from sqlmodel_ui.views.form import FormView
        meta = build_model_meta(Widget)
        return FormView(meta, view_spec or ViewSpec())

    def test_create_mode_hides_pk(self):
        fv = self._make_form()
        field_names = [f.name for f in fv._visible_fields("create")]
        assert "id" not in field_names

    def test_create_mode_shows_regular_fields(self):
        fv = self._make_form()
        field_names = [f.name for f in fv._visible_fields("create")]
        assert "name" in field_names
        assert "quantity" in field_names
        assert "active" in field_names

    def test_edit_mode_includes_pk(self):
        fv = self._make_form()
        field_names = [f.name for f in fv._visible_fields("edit")]
        assert "id" in field_names

    def test_hidden_fields_excluded(self):
        fv = self._make_form(ViewSpec(hidden_fields=["notes"]))
        for mode in ("create", "edit"):
            field_names = [f.name for f in fv._visible_fields(mode)]
            assert "notes" not in field_names

    def test_field_order_respected(self):
        fv = self._make_form(ViewSpec(field_order=["quantity", "name"]))
        fields = fv._visible_fields("create")
        names = [f.name for f in fields]
        # quantity should come before name
        assert names.index("quantity") < names.index("name")


# ---------------------------------------------------------------------------
# FormView — _is_editable
# ---------------------------------------------------------------------------

class TestFormViewIsEditable:
    def _make_form(self, view_spec=None):
        from sqlmodel_ui.views.form import FormView
        meta = build_model_meta(Widget)
        return FormView(meta, view_spec or ViewSpec())

    def _field(self, name):
        meta = build_model_meta(Widget)
        return meta.get_field(name)

    def test_pk_not_editable(self):
        fv = self._make_form()
        assert fv._is_editable(self._field("id")) is False

    def test_regular_field_editable(self):
        fv = self._make_form()
        assert fv._is_editable(self._field("name")) is True

    def test_readonly_fields_not_editable(self):
        fv = self._make_form(ViewSpec(readonly_fields=["name"]))
        assert fv._is_editable(self._field("name")) is False

    def test_editable_fields_restrict(self):
        fv = self._make_form(ViewSpec(editable_fields=["quantity"]))
        assert fv._is_editable(self._field("quantity")) is True
        assert fv._is_editable(self._field("name")) is False


# ---------------------------------------------------------------------------
# _make_widget — correct Panel widget types
# ---------------------------------------------------------------------------

class TestMakeWidget:
    def _fm(self, name, python_type, primary_key=False, nullable=False, foreign_key=None):
        return FieldMeta(
            name=name,
            python_type=python_type,
            nullable=nullable,
            default=None,
            primary_key=primary_key,
            foreign_key=foreign_key,
            description=None,
        )

    def test_str_returns_text_input(self):
        import panel as pn
        from sqlmodel_ui.views.form import _make_widget
        w = _make_widget(self._fm("name", str), "hello", False)
        assert isinstance(w, pn.widgets.TextInput)
        assert w.value == "hello"

    def test_int_returns_int_input(self):
        import panel as pn
        from sqlmodel_ui.views.form import _make_widget
        w = _make_widget(self._fm("quantity", int), 5, False)
        assert isinstance(w, pn.widgets.IntInput)
        assert w.value == 5

    def test_float_returns_float_input(self):
        import panel as pn
        from sqlmodel_ui.views.form import _make_widget
        w = _make_widget(self._fm("price", float), 3.14, False)
        assert isinstance(w, pn.widgets.FloatInput)
        assert w.value == pytest.approx(3.14)

    def test_bool_returns_checkbox(self):
        import panel as pn
        from sqlmodel_ui.views.form import _make_widget
        w = _make_widget(self._fm("active", bool), True, False)
        assert isinstance(w, pn.widgets.Checkbox)
        assert w.value is True

    def test_datetime_returns_datetime_picker(self):
        import panel as pn
        from sqlmodel_ui.views.form import _make_widget
        dt = datetime.datetime(2024, 1, 15, 12, 0)
        w = _make_widget(self._fm("created_at", datetime.datetime), dt, False)
        assert isinstance(w, pn.widgets.DatetimePicker)
        assert w.value == dt

    def test_date_returns_date_picker(self):
        import panel as pn
        from sqlmodel_ui.views.form import _make_widget
        d = datetime.date(2024, 1, 15)
        w = _make_widget(self._fm("scheduled_on", datetime.date), d, False)
        assert isinstance(w, pn.widgets.DatePicker)
        assert w.value == d

    def test_readonly_returns_static_text(self):
        import panel as pn
        from sqlmodel_ui.views.form import _make_widget
        w = _make_widget(self._fm("id", int, primary_key=True), 42, True)
        assert isinstance(w, pn.widgets.StaticText)
        assert w.value == "42"

    def test_none_value_str_defaults_to_empty(self):
        import panel as pn
        from sqlmodel_ui.views.form import _make_widget
        w = _make_widget(self._fm("notes", str, nullable=True), None, False)
        assert isinstance(w, pn.widgets.TextInput)
        assert w.value == ""

    def test_none_value_int_defaults_to_none(self):
        import panel as pn
        from sqlmodel_ui.views.form import _make_widget
        w = _make_widget(self._fm("count", int, nullable=True), None, False)
        assert isinstance(w, pn.widgets.IntInput)
        assert w.value is None

    def test_label_derived_from_field_name(self):
        import panel as pn
        from sqlmodel_ui.views.form import _make_widget
        w = _make_widget(self._fm("order_count", int), 0, False)
        assert w.name == "Order Count"


# ---------------------------------------------------------------------------
# FormView.render — returns a Panel Column
# ---------------------------------------------------------------------------

class TestFormViewRender:
    def _make_form(self, view_spec=None, engine=None):
        from sqlmodel_ui.views.form import FormView
        meta = build_model_meta(Widget)
        fv = FormView(meta, view_spec or ViewSpec())
        fv._engine = engine
        fv._on_cancel = lambda: None
        return fv

    def test_render_create_returns_column(self):
        import panel as pn
        fv = self._make_form()
        result = fv.render([])
        assert isinstance(result, pn.Column)

    def test_render_edit_returns_column(self):
        import panel as pn
        fv = self._make_form()
        result = fv.render([{"id": 1, "name": "Test", "quantity": 5,
                              "price": 1.0, "active": True, "notes": None}])
        assert isinstance(result, pn.Column)

    def test_render_create_title_says_new(self):
        from sqlmodel_ui.views.form import FormView
        import panel as pn
        meta = build_model_meta(Widget)
        fv = FormView(meta)
        fv._engine = None
        result = fv.render([])
        # First object in the column is the title Markdown
        title_pane = result.objects[0]
        assert isinstance(title_pane, pn.pane.Markdown)
        assert "New" in title_pane.object

    def test_render_edit_title_says_edit(self):
        from sqlmodel_ui.views.form import FormView
        import panel as pn
        meta = build_model_meta(Widget)
        fv = FormView(meta)
        fv._engine = None
        result = fv.render([{"id": 1, "name": "x", "quantity": 0,
                              "price": 0.0, "active": True, "notes": None}])
        title_pane = result.objects[0]
        assert "Edit" in title_pane.object


# ---------------------------------------------------------------------------
# DetailView — _visible_fields
# ---------------------------------------------------------------------------

class TestDetailViewVisibleFields:
    def _make_detail(self, view_spec=None):
        from sqlmodel_ui.views.detail import DetailView
        meta = build_model_meta(Widget)
        return DetailView(meta, view_spec or ViewSpec())

    def test_all_fields_visible_by_default(self):
        dv = self._make_detail()
        names = [f.name for f in dv._visible_fields()]
        assert "id" in names
        assert "name" in names

    def test_hidden_fields_excluded(self):
        dv = self._make_detail(ViewSpec(hidden_fields=["notes", "price"]))
        names = [f.name for f in dv._visible_fields()]
        assert "notes" not in names
        assert "price" not in names

    def test_field_order_respected(self):
        dv = self._make_detail(ViewSpec(field_order=["quantity", "name", "id"]))
        names = [f.name for f in dv._visible_fields()]
        assert names.index("quantity") < names.index("name")
        assert names.index("name") < names.index("id")


# ---------------------------------------------------------------------------
# DetailView.render — basic rendering
# ---------------------------------------------------------------------------

class TestDetailViewRender:
    RECORD = {
        "id": 7, "name": "Sprocket", "quantity": 42,
        "price": 9.99, "active": True, "notes": None,
    }

    def _make_detail(self, view_spec=None):
        from sqlmodel_ui.views.detail import DetailView
        meta = build_model_meta(Widget)
        dv = DetailView(meta, view_spec or ViewSpec())
        dv._on_back = lambda: None
        return dv

    def test_render_no_data_returns_alert(self):
        import panel as pn
        dv = self._make_detail()
        result = dv.render([])
        assert isinstance(result, pn.pane.Alert)

    def test_render_with_data_returns_column(self):
        import panel as pn
        dv = self._make_detail()
        result = dv.render([self.RECORD])
        assert isinstance(result, pn.Column)

    def test_render_title_contains_pk(self):
        import panel as pn
        dv = self._make_detail()
        result = dv.render([self.RECORD])
        title = result.objects[0]
        assert isinstance(title, pn.pane.Markdown)
        assert "7" in title.object

    def test_render_has_back_edit_delete_buttons(self):
        import panel as pn
        dv = self._make_detail()
        result = dv.render([self.RECORD])
        # Second object is the button Row
        btn_row = result.objects[1]
        assert isinstance(btn_row, pn.Row)
        btn_labels = [b.name for b in btn_row.objects
                      if isinstance(b, pn.widgets.Button)]
        assert any("Back" in lbl for lbl in btn_labels)
        assert any("Edit" in lbl for lbl in btn_labels)
        assert any("Delete" in lbl for lbl in btn_labels)


# ---------------------------------------------------------------------------
# DetailView — FK link rendering
# ---------------------------------------------------------------------------

class TestDetailViewFKLinks:
    TAG_RECORD = {"id": 1, "widget_id": 7, "label": "featured"}

    def test_fk_field_rendered_as_markdown_link(self):
        import panel as pn
        from sqlmodel_ui.views.detail import DetailView
        meta = build_model_meta(WidgetTag)
        dv = DetailView(meta)
        dv._prefix = "/admin"
        dv._on_back = lambda: None
        result = dv.render([self.TAG_RECORD])
        # Find the Markdown pane for widget_id
        md_panes = [o for o in result.objects if isinstance(o, pn.pane.Markdown)
                    and "Widget Id" in o.object]
        assert len(md_panes) == 1
        assert "/admin/ui/widget/7" in md_panes[0].object

    def test_fk_link_value_in_text(self):
        import panel as pn
        from sqlmodel_ui.views.detail import DetailView
        meta = build_model_meta(WidgetTag)
        dv = DetailView(meta)
        dv._prefix = ""
        dv._on_back = lambda: None
        result = dv.render([self.TAG_RECORD])
        md_panes = [o for o in result.objects if isinstance(o, pn.pane.Markdown)
                    and "Widget Id" in o.object]
        # The FK value (7) appears as the link text
        assert "[7]" in md_panes[0].object


# ---------------------------------------------------------------------------
# TableView — column config
# ---------------------------------------------------------------------------

class TestTableViewColumnConfig:
    def test_bool_column_has_tick_cross_editor(self):
        from sqlmodel_ui.views.table import _column_config
        from sqlmodel_ui.viewspec import ViewSpec
        fm = FieldMeta(
            name="active", python_type=bool, nullable=False, default=True,
            primary_key=False, foreign_key=None, description=None,
        )
        cfg = _column_config(fm, ViewSpec())
        assert cfg.get("editor") == "tickCross"

    def test_pk_column_is_readonly(self):
        from sqlmodel_ui.views.table import _is_editable
        fm = FieldMeta(
            name="id", python_type=int, nullable=True, default=None,
            primary_key=True, foreign_key=None, description=None,
        )
        assert _is_editable(fm, ViewSpec()) is False

    def test_readonly_viewspec_field_not_editable(self):
        from sqlmodel_ui.views.table import _is_editable
        fm = FieldMeta(
            name="name", python_type=str, nullable=False, default=None,
            primary_key=False, foreign_key=None, description=None,
        )
        vs = ViewSpec(readonly_fields=["name"])
        assert _is_editable(fm, vs) is False

    def test_description_becomes_tooltip(self):
        from sqlmodel_ui.views.table import _column_config
        fm = FieldMeta(
            name="notes", python_type=str, nullable=True, default=None,
            primary_key=False, foreign_key=None, description="Free text notes",
        )
        cfg = _column_config(fm, ViewSpec())
        assert cfg.get("headerTooltip") == "Free text notes"
