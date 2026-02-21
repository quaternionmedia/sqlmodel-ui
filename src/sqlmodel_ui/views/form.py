"""
views/form.py — Create/edit form view

Generates Panel widgets per field type from ModelMeta.
Submits via direct SQLModel session access:
  - Create mode (data=[])  → inserts a new record
  - Edit mode   (data=[d]) → updates the record whose PK matches data[0]

Usage from panel_app::

    fv = FormView(meta, view_spec)
    fv._engine = engine           # required before render()
    fv._on_success = lambda record_id, mode: ...
    fv._on_cancel  = lambda: ...
    widget = fv.render([])             # create
    widget = fv.render([record_dict])  # edit
"""
from __future__ import annotations

import datetime
from typing import Any, Callable

from sqlmodel_ui.bridge import FieldMeta, ModelMeta
from sqlmodel_ui.views.base import BaseView
from sqlmodel_ui.viewspec import ViewSpec


# ---------------------------------------------------------------------------
# Widget factory
# ---------------------------------------------------------------------------

def _make_widget(fm: FieldMeta, initial_value: Any, is_readonly: bool):
    """Return an appropriate Panel widget for *fm*."""
    import panel as pn

    label = fm.name.replace("_", " ").title()
    pt = fm.python_type

    if is_readonly:
        display = str(initial_value) if initial_value is not None else "—"
        return pn.widgets.StaticText(name=label, value=display)

    if pt is bool:
        val = bool(initial_value) if initial_value is not None else False
        return pn.widgets.Checkbox(name=label, value=val)
    elif pt is int:
        val = int(initial_value) if initial_value is not None else None
        return pn.widgets.IntInput(name=label, value=val, step=1)
    elif pt is float:
        val = float(initial_value) if initial_value is not None else None
        return pn.widgets.FloatInput(name=label, value=val)
    elif pt is datetime.datetime:
        val = initial_value if isinstance(initial_value, datetime.datetime) else None
        return pn.widgets.DatetimePicker(name=label, value=val)
    elif pt is datetime.date:
        val = initial_value if isinstance(initial_value, datetime.date) else None
        return pn.widgets.DatePicker(name=label, value=val)
    else:
        # str and all other types
        val = str(initial_value) if initial_value is not None else ""
        return pn.widgets.TextInput(
            name=label, value=val, placeholder=f"Enter {label.lower()}"
        )


# ---------------------------------------------------------------------------
# FormView
# ---------------------------------------------------------------------------

class FormView(BaseView):
    """
    Form view for creating and editing records.

    Respects ViewSpec: hidden_fields, readonly_fields, editable_fields,
    field_order.  The PK field is hidden in create mode and shown as
    read-only in edit mode.

    Callbacks (set as instance attributes before calling render)::

        fv._engine     = sqlalchemy_engine
        fv._on_success = callable(record_id, mode)   # mode: "create" | "edit"
        fv._on_cancel  = callable()
    """

    name = "form"

    def __init__(self, meta: ModelMeta, view_spec: ViewSpec | None = None) -> None:
        super().__init__(meta)
        self.view_spec = view_spec or ViewSpec()
        # Set by panel_app before calling render():
        self._engine = None
        self._on_success: Callable[[Any, str], None] | None = None
        self._on_cancel: Callable[[], None] | None = None

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _visible_fields(self, mode: str) -> list[FieldMeta]:
        """Fields to show in the form, respecting mode and ViewSpec."""
        vs = self.view_spec
        pk = self.meta.primary_key_field
        fields = [
            f for f in self.meta.data_fields
            if f.name not in vs.hidden_fields
            and not (mode == "create" and f.name == pk)  # hide PK when creating
        ]
        if vs.field_order:
            ordered = [f for name in vs.field_order for f in fields if f.name == name]
            remaining = [f for f in fields if f.name not in vs.field_order]
            fields = ordered + remaining
        return fields

    def _is_editable(self, fm: FieldMeta) -> bool:
        vs = self.view_spec
        if fm.primary_key or fm.name in vs.readonly_fields:
            return False
        if vs.editable_fields and fm.name not in vs.editable_fields:
            return False
        return True

    # ------------------------------------------------------------------
    # render()
    # ------------------------------------------------------------------

    def render(self, data: list[dict[str, Any]]):  # noqa: D102
        import panel as pn
        from sqlmodel import Session

        mode = "edit" if data else "create"
        initial = data[0] if data else {}
        pk_field = self.meta.primary_key_field
        record_id = initial.get(pk_field) if initial else None

        # Build per-field widgets
        fields = self._visible_fields(mode)
        widgets: dict[str, Any] = {}
        rows: list = []
        for fm in fields:
            val = initial.get(fm.name)
            is_ro = not self._is_editable(fm)
            w = _make_widget(fm, val, is_ro)
            widgets[fm.name] = w
            rows.append(w)

        # Inline status/error display
        status = pn.pane.Alert(
            "", alert_type="danger", visible=False, sizing_mode="stretch_width"
        )

        # Buttons
        submit_label = "Save Changes" if mode == "edit" else "Create Record"
        submit_btn = pn.widgets.Button(
            name=submit_label, button_type="primary", width=160
        )
        cancel_btn = pn.widgets.Button(name="Cancel", width=100)

        def on_submit(event):
            submit_btn.disabled = True
            status.visible = False
            try:
                vs = self.view_spec
                # Collect values only from editable (non-StaticText) widgets
                values = {
                    name: w.value
                    for name, w in widgets.items()
                    if not isinstance(w, pn.widgets.StaticText)
                }

                engine = self._engine
                model_class = self.meta.model_class

                with Session(engine) as session:
                    if mode == "create":
                        record = model_class(**values)
                        _fire(model_class, "on_before_create", record, values)
                        session.add(record)
                        session.commit()
                        session.refresh(record)
                        affected_id = getattr(record, pk_field)
                        _fire(model_class, "on_after_create", record, values)
                    else:
                        record = session.get(model_class, record_id)
                        if record is None:
                            _set_error(status, "Record not found.")
                            return
                        _fire(model_class, "on_before_update", record, values)
                        for k, v in values.items():
                            setattr(record, k, v)
                        session.add(record)
                        session.commit()
                        affected_id = record_id
                        _fire(model_class, "on_after_update", record, values)

                if self._on_success:
                    self._on_success(affected_id, mode)

            except Exception as exc:
                _set_error(status, str(exc))
            finally:
                submit_btn.disabled = False

        def on_cancel(event):
            if self._on_cancel:
                self._on_cancel()

        submit_btn.on_click(on_submit)
        cancel_btn.on_click(on_cancel)

        title = self.meta.model_name.replace("_", " ").title()
        mode_label = "Edit" if mode == "edit" else "New"

        return pn.Column(
            pn.pane.Markdown(f"## {mode_label} {title}", sizing_mode="stretch_width"),
            status,
            *rows,
            pn.Row(submit_btn, cancel_btn, margin=(10, 0, 0, 0)),
            sizing_mode="stretch_width",
        )

    def on_mutation(self, record_id: Any, changes: dict[str, Any] | None) -> None:
        pass


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _set_error(status_pane, message: str) -> None:
    status_pane.alert_type = "danger"
    status_pane.object = message
    status_pane.visible = True


def _fire(model_class: type, event: str, record: Any, changes: Any) -> None:
    """Dispatch a lifecycle event.

    on_before_* exceptions are re-raised so hooks can abort writes.
    on_after_*  exceptions are swallowed so one bad hook can't break others.
    """
    try:
        from sqlmodel_ui import events
        events.fire(model_class, event, record, changes)
    except Exception:
        if event.startswith("on_before_"):
            raise
        pass
