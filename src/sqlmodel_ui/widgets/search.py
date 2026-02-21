"""
widgets/search.py — Full-text search widget (Phase 5)

A text input that filters the Tabulator widget client-side by doing a
case-insensitive substring match across all visible string columns.

Usage (in panel_app.show_table)::

    from sqlmodel_ui.widgets.search import build_search_widget

    search_bar, apply_search = build_search_widget(meta, view_spec)
    search_bar   — pn.widgets.TextInput to add to the layout
    apply_search — callable(df) → filtered_df, used internally by the widget

The widget is self-wiring: it watches its own ``value`` param and updates
the Tabulator's ``.value`` directly.  panel_app only needs to add the
TextInput to the layout.

Public API
----------
build_search_widget(meta, view_spec, table_widget, full_df_fn=None)
    Returns a ``pn.Row`` containing the search TextInput and a Clear button.
    Wired directly to *table_widget*.
"""
from __future__ import annotations

from typing import Callable

from sqlmodel_ui.bridge import ModelMeta
from sqlmodel_ui.viewspec import ViewSpec


def build_search_widget(
    meta: ModelMeta,
    view_spec: ViewSpec | None = None,
    table_widget=None,
    full_df_fn: Callable | None = None,
):
    """
    Build a full-text search bar wired to *table_widget*.

    Parameters
    ----------
    meta:           ModelMeta for the model being searched.
    view_spec:      ViewSpec (for hidden_fields).
    table_widget:   A Panel Tabulator widget whose ``.value`` is updated
                    as the user types.
    full_df_fn:     Zero-argument callable returning a fresh ``pd.DataFrame``
                    of all records (used to restore data on Clear).

    Returns
    -------
    pn.Row containing the TextInput and a Clear button.  Returns an empty
    ``pn.Row`` if there are no searchable string columns.
    """
    import panel as pn
    import pandas as pd

    vs = view_spec or ViewSpec()
    hidden = set(vs.hidden_fields)

    # Collect string-type field names (excluding hidden)
    str_fields = [
        f.name
        for f in meta.data_fields
        if f.name not in hidden and f.python_type is str
    ]

    if not str_fields or table_widget is None:
        return pn.Row()

    search_input = pn.widgets.TextInput(
        placeholder=f"Search {meta.model_name.replace('_', ' ').title()}…",
        width=280,
        name="",
    )
    clear_btn = pn.widgets.Button(name="Clear", width=70)

    # Snapshot full DataFrame at construction (lazy — populated on first search)
    _full_df: list[pd.DataFrame | None] = [None]

    def _get_full_df() -> pd.DataFrame:
        if _full_df[0] is None:
            if full_df_fn is not None:
                _full_df[0] = full_df_fn()
            else:
                _full_df[0] = table_widget.value.copy()
        return _full_df[0]

    def _apply_search(event=None) -> None:
        query = search_input.value.strip().lower()
        full_df = _get_full_df()

        if not query or full_df is None or full_df.empty:
            table_widget.value = full_df if full_df is not None else table_widget.value
            return

        # Mask: any row where any str_field contains the query
        mask = pd.Series([False] * len(full_df), index=full_df.index)
        for col in str_fields:
            if col in full_df.columns:
                col_mask = (
                    full_df[col]
                    .fillna("")
                    .astype(str)
                    .str.lower()
                    .str.contains(query, regex=False)
                )
                mask = mask | col_mask

        table_widget.value = full_df[mask].reset_index(drop=True)

    def _clear(event=None) -> None:
        search_input.value = ""
        full_df = _get_full_df()
        if full_df is not None:
            table_widget.value = full_df.copy()

    search_input.param.watch(_apply_search, "value")
    clear_btn.on_click(_clear)

    return pn.Row(search_input, clear_btn, margin=(0, 0, 8, 0))
