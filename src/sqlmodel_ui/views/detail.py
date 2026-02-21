"""
views/detail.py — Single-record detail view

Renders a single record as labelled read-only fields.
Foreign key fields are shown as clickable links to the related model.
Provides Edit, Delete, and Back action buttons via callbacks set by
the parent (panel_app).

Usage from panel_app::

    dv = DetailView(meta, view_spec)
    dv._prefix    = "/admin"      # optional URL prefix
    dv._on_back   = lambda: ...
    dv._on_edit   = lambda record_id: ...
    dv._on_delete = lambda record_id: ...
    widget = dv.render([record_dict])
"""
from __future__ import annotations

from typing import Any, Callable

from sqlmodel_ui.bridge import FieldMeta, ModelMeta
from sqlmodel_ui.views.base import BaseView
from sqlmodel_ui.viewspec import ViewSpec


class DetailView(BaseView):
    """
    Detail view for a single model record.

    Callbacks (set as instance attributes before calling render)::

        dv._prefix    = url_prefix_string   # default ""
        dv._on_back   = callable()
        dv._on_edit   = callable(record_id)
        dv._on_delete = callable(record_id)
    """

    name = "detail"

    def __init__(self, meta: ModelMeta, view_spec: ViewSpec | None = None) -> None:
        super().__init__(meta)
        self.view_spec = view_spec or ViewSpec()
        # Set by panel_app before calling render():
        self._prefix: str = ""
        self._on_back: Callable[[], None] | None = None
        self._on_edit: Callable[[Any], None] | None = None
        self._on_delete: Callable[[Any], None] | None = None

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _visible_fields(self) -> list[FieldMeta]:
        vs = self.view_spec
        fields = [f for f in self.meta.data_fields if f.name not in vs.hidden_fields]
        if vs.field_order:
            ordered = [f for name in vs.field_order for f in fields if f.name == name]
            remaining = [f for f in fields if f.name not in vs.field_order]
            fields = ordered + remaining
        return fields

    # ------------------------------------------------------------------
    # render()
    # ------------------------------------------------------------------

    def render(self, data: list[dict[str, Any]]):  # noqa: D102
        import panel as pn

        if not data:
            return pn.pane.Alert(
                "No record selected.", alert_type="warning", sizing_mode="stretch_width"
            )

        record = data[0]
        pk_field = self.meta.primary_key_field
        pk_val = record.get(pk_field, "?")
        title = self.meta.model_name.replace("_", " ").title()

        # Action buttons
        back_btn = pn.widgets.Button(name="\u2190 Back", width=100)
        edit_btn = pn.widgets.Button(name="Edit", button_type="primary", width=100)
        delete_btn = pn.widgets.Button(name="Delete", button_type="danger", width=100)

        back_btn.on_click(lambda e: self._on_back() if self._on_back else None)
        edit_btn.on_click(lambda e: self._on_edit(pk_val) if self._on_edit else None)
        delete_btn.on_click(
            lambda e: self._on_delete(pk_val) if self._on_delete else None
        )

        # Field rows
        rows: list = []
        for fm in self._visible_fields():
            val = record.get(fm.name)
            label = fm.name.replace("_", " ").title()

            if fm.foreign_key and val is not None:
                # FK: render as a clickable Markdown link to the related model
                related_model = fm.foreign_key.split(".")[0]
                link_url = f"{self._prefix}/ui/{related_model}/{val}"
                rows.append(
                    pn.pane.Markdown(
                        f"**{label}:** [{val}]({link_url})",
                        sizing_mode="stretch_width",
                    )
                )
            else:
                display_val = str(val) if val is not None else "\u2014"
                rows.append(
                    pn.widgets.StaticText(
                        name=label,
                        value=display_val,
                        sizing_mode="stretch_width",
                    )
                )

        return pn.Column(
            pn.pane.Markdown(
                f"## {title} \u2014 Record #{pk_val}", sizing_mode="stretch_width"
            ),
            pn.Row(back_btn, edit_btn, delete_btn, margin=(0, 0, 10, 0)),
            pn.layout.Divider(),
            *rows,
            sizing_mode="stretch_width",
        )

    def on_mutation(self, record_id: Any, changes: dict[str, Any] | None) -> None:
        pass
