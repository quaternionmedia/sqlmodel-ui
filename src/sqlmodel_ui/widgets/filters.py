"""
widgets/filters.py — Reusable filter bar widget

Renders a row of filter controls above a Tabulator widget.
Controls are derived automatically from the model's fields:

    str fields       → TextInput (substring match, case-insensitive)
                       or Select (when ≤20 unique values in the column)
    bool fields      → Select  ("Any" / "Yes" / "No")
    int/float fields → RangeSlider (min/max derived from the current data)

Wiring
------
build_filter_bar() returns a Panel Column.  It watches for widget changes and
re-filters the Tabulator's DataFrame in-place (no DB round-trip for normal
use; an optional full_df_fn callable re-fetches the complete dataset on Reset).

Usage
-----
    filter_bar = build_filter_bar(
        meta=reg.meta,
        view_spec=reg.view_spec,
        table_widget=tabulator,
        full_df_fn=lambda: pd.DataFrame(fetch_data()),
    )
"""
from __future__ import annotations

import datetime
from typing import Any, Callable

from sqlmodel_ui.bridge import ModelMeta
from sqlmodel_ui.viewspec import ViewSpec

# Maximum unique string values before falling back to free-text search
_MAX_ENUM_VALUES = 20


def build_filter_bar(
    meta: ModelMeta,
    view_spec: ViewSpec,
    table_widget,
    full_df_fn: Callable[[], Any] | None = None,
) -> Any:
    """
    Return a Panel Column containing a filter bar for *table_widget*.

    Parameters
    ----------
    meta:
        Model metadata used to discover filterable fields.
    view_spec:
        ViewSpec instance; hidden fields are excluded from the filter bar.
    table_widget:
        A ``panel.widgets.Tabulator`` instance whose ``.value`` will be
        updated when filters change.
    full_df_fn:
        Optional callable returning a fresh ``pd.DataFrame`` with all rows
        (used to reset filters and re-apply from scratch).
        If not supplied, the filter bar snapshots the initial Tabulator value.

    Returns
    -------
    pn.Column
        Column containing the filter controls and a Reset button.
        Returns an empty Column if no filterable fields exist.
    """
    import pandas as pd
    import panel as pn

    # Snapshot the full (unfiltered) DataFrame at construction time
    if full_df_fn is not None:
        _full_df: list[Any] = [full_df_fn()]
    else:
        _full_df = [table_widget.value.copy()]

    hidden = set(view_spec.hidden_fields)
    filterable = [
        f for f in meta.data_fields
        if f.name not in hidden
        and not f.primary_key
        and f.python_type in (str, int, float, bool)
    ]

    if not filterable:
        return pn.Column()

    # ------------------------------------------------------------------
    # Build one control per filterable field
    # ------------------------------------------------------------------
    controls: dict[str, Any] = {}   # field_name → widget

    for fm in filterable:
        label = fm.name.replace("_", " ").title()

        if fm.python_type == bool:
            w = pn.widgets.Select(
                name=label,
                options={"Any": None, "Yes": True, "No": False},
                value=None,
                width=120,
            )
            controls[fm.name] = w

        elif fm.python_type == str:
            # Low-cardinality str → dropdown; otherwise free-text
            col_data = (
                _full_df[0][fm.name].dropna()
                if fm.name in _full_df[0].columns
                else pd.Series(dtype=str)
            )
            unique_vals = col_data.unique().tolist()
            if 1 < len(unique_vals) <= _MAX_ENUM_VALUES:
                options: dict = {"Any": None}
                options.update({str(v): v for v in sorted(unique_vals)})
                w = pn.widgets.Select(name=label, options=options, value=None, width=150)
            else:
                w = pn.widgets.TextInput(
                    name=label, placeholder=f"Filter {label}…", width=150
                )
            controls[fm.name] = w

        elif fm.python_type in (int, float):
            if fm.name not in _full_df[0].columns:
                continue
            col = _full_df[0][fm.name].dropna()
            if col.empty:
                continue
            lo, hi = float(col.min()), float(col.max())
            if lo >= hi:
                continue   # no useful range to filter on
            step = 1.0 if fm.python_type == int else (hi - lo) / 100
            w = pn.widgets.RangeSlider(
                name=label,
                start=lo, end=hi,
                value=(lo, hi),
                step=step,
                width=200,
            )
            controls[fm.name] = w

    if not controls:
        return pn.Column()

    reset_btn = pn.widgets.Button(name="Reset", button_type="light", width=90)

    # ------------------------------------------------------------------
    # Filter logic — re-applied whenever any control changes
    # ------------------------------------------------------------------

    def _apply_filters(_event=None) -> None:
        df: Any = _full_df[0].copy()

        for fname, widget in controls.items():
            if fname not in df.columns:
                continue
            val = widget.value

            if isinstance(widget, pn.widgets.TextInput):
                if val:
                    df = df[
                        df[fname].astype(str).str.contains(val, case=False, na=False)
                    ]

            elif isinstance(widget, pn.widgets.Select):
                if val is not None:
                    df = df[df[fname] == val]

            elif isinstance(widget, pn.widgets.RangeSlider):
                lo, hi = val
                df = df[(df[fname] >= lo) & (df[fname] <= hi)]

        table_widget.value = df

    def _reset(_event=None) -> None:
        # Optionally re-fetch the full dataset
        if full_df_fn is not None:
            _full_df[0] = full_df_fn()
        # Reset every control to its zero state
        for fname, widget in controls.items():
            if isinstance(widget, pn.widgets.TextInput):
                widget.value = ""
            elif isinstance(widget, pn.widgets.Select):
                widget.value = None
            elif isinstance(widget, pn.widgets.RangeSlider):
                col = _full_df[0][fname].dropna() if fname in _full_df[0].columns else None
                if col is not None and not col.empty:
                    widget.value = (float(col.min()), float(col.max()))
        table_widget.value = _full_df[0].copy()

    # Wire every control to _apply_filters
    for widget in controls.values():
        if isinstance(widget, pn.widgets.TextInput):
            widget.param.watch(_apply_filters, "value")
        elif isinstance(widget, pn.widgets.Select):
            widget.param.watch(_apply_filters, "value")
        elif isinstance(widget, pn.widgets.RangeSlider):
            # value_throttled fires only after the user releases the slider
            widget.param.watch(_apply_filters, "value_throttled")

    reset_btn.on_click(_reset)

    return pn.Column(
        pn.Row(
            pn.pane.Markdown("**Filters:**", align="center", width=70),
            *controls.values(),
            reset_btn,
            margin=(0, 0, 5, 0),
        ),
        sizing_mode="stretch_width",
    )
