"""
views/table.py — Tabular data view (default)

Generates a panel.widgets.Tabulator configuration from ModelMeta.
Column editor types are wired from Python types:
    str       → TextEditor
    int/float → NumberEditor
    datetime  → DateEditor
    bool      → CheckboxEditor
"""
from __future__ import annotations

import datetime
from typing import Any

import panel as pn

from sqlmodel_ui.bridge import FieldMeta, ModelMeta
from sqlmodel_ui.views.base import BaseView
from sqlmodel_ui.viewspec import ViewSpec


# ---------------------------------------------------------------------------
# Column type mapping
# ---------------------------------------------------------------------------

_EDITOR_MAP: dict[type, str] = {
    str: "input",       # Tabulator.js editor name (not "text")
    int: "number",
    float: "number",
    bool: "tickCross",
    datetime.datetime: "datetime",
    datetime.date: "date",
}

_FORMATTER_MAP: dict[type, str] = {
    bool: "tickCross",
    datetime.datetime: "datetime",
    datetime.date: "datetime",
}


def _is_editable(fm: FieldMeta, view_spec: ViewSpec) -> bool:
    """Return True if *fm* should allow inline editing."""
    if fm.primary_key or fm.name in view_spec.readonly_fields:
        return False
    if view_spec.editable_fields and fm.name not in view_spec.editable_fields:
        return False
    return True


def _column_config(fm: FieldMeta, view_spec: ViewSpec) -> dict:
    """
    Return a Tabulator.js column configuration dict for *fm*.

    Intended for future use in per-column ``configuration`` overrides.
    All editor names here must be valid Tabulator.js editor identifiers
    (e.g. ``"input"``, ``"number"``, ``"tickCross"``).
    """
    formatter = _FORMATTER_MAP.get(fm.python_type, None)

    cfg: dict = {"title": fm.name.replace("_", " ").title(), "headerFilter": True}

    if not _is_editable(fm, view_spec):
        cfg["editable"] = False
    else:
        cfg["editor"] = _EDITOR_MAP.get(fm.python_type, "input")

    if formatter:
        cfg["formatter"] = formatter
    if fm.description:
        cfg["headerTooltip"] = fm.description

    return cfg


# ---------------------------------------------------------------------------
# TableView
# ---------------------------------------------------------------------------

class TableView(BaseView):
    """
    Default tabular view backed by ``panel.widgets.Tabulator``.

    Supports:
    - Sortable, filterable columns
    - Inline cell editing (respects ViewSpec readonly/editable)
    - Pagination (server-side, page_size configurable)
    - Row selection for bulk actions
    """

    name = "table"

    def __init__(self, meta: ModelMeta, view_spec: ViewSpec | None = None) -> None:
        super().__init__(meta)
        self.view_spec = view_spec or ViewSpec()
        self._widget: pn.widgets.Tabulator | None = None

    def _visible_fields(self) -> list[FieldMeta]:
        """Return fields in display order, excluding hidden ones."""
        vs = self.view_spec
        fields = [f for f in self.meta.data_fields if f.name not in vs.hidden_fields]

        if vs.field_order:
            ordered = [f for name in vs.field_order for f in fields if f.name == name]
            remaining = [f for f in fields if f.name not in vs.field_order]
            fields = ordered + remaining

        return fields

    def _build_tabulator_columns(self) -> list[dict]:
        return [_column_config(f, self.view_spec) for f in self._visible_fields()]

    def render(self, data: list[dict[str, Any]]):
        """Build and return a ``panel.widgets.Tabulator`` populated with *data*."""
        import pandas as pd

        fields = self._visible_fields()
        field_names = [f.name for f in fields]

        if data:
            df = pd.DataFrame(data, columns=field_names)
        else:
            df = pd.DataFrame(columns=field_names)

        # editors: Panel/Bokeh parameter — only include columns that ARE editable.
        # Never pass False; omitting a column leaves it non-editable by default.
        editors = {
            f.name: _EDITOR_MAP.get(f.python_type, "input")
            for f in fields
            if _is_editable(f, self.view_spec)
        }

        # formatters: Tabulator.js column-level display formatters.
        formatters = {
            f.name: _FORMATTER_MAP[f.python_type]
            for f in fields
            if f.python_type in _FORMATTER_MAP
        }

        self._widget = pn.widgets.Tabulator(
            df,
            pagination="remote",
            page_size=self.view_spec.page_size,
            selectable=bool(self.view_spec.bulk_actions),
            # header_filters=True lets Panel generate per-column headerFilter
            # entries in the Bokeh model. Do NOT use configuration={columnDefaults}
            # — Panel merges that dict with its own, causing ghost columns.
            header_filters=True,
            titles={f.name: f.name.replace("_", " ").title() for f in fields},
            editors=editors,
            formatters=formatters,
            name=f"{self.meta.model_name}_table",
        )

        return self._widget

    def on_mutation(self, record_id: Any, changes: dict[str, Any] | None) -> None:
        """Patch the in-memory DataFrame when the sync engine signals a change."""
        if self._widget is None:
            return

        df = self._widget.value.copy()
        pk = self.meta.primary_key_field

        if changes is None:
            # Deletion
            df = df[df[pk] != record_id]
        else:
            mask = df[pk] == record_id
            if mask.any():
                for col, val in changes.items():
                    if col in df.columns:
                        df.loc[mask, col] = val
            else:
                # New row — append
                import pandas as pd
                new_row = {f.name: None for f in self.meta.data_fields}
                new_row.update(changes)
                new_row[pk] = record_id
                df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)

        self._widget.value = df
