"""
widgets/bulk_actions.py — Bulk select + action toolbar

BulkAction defines a single bulk operation (label, field mutations,
optional confirmation text).  build_bulk_toolbar() wires a set of
BulkActions to a Tabulator widget and returns a Panel Row of buttons
that are enabled only when rows are selected.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class BulkAction:
    """
    A single bulk action shown in the toolbar when rows are selected.

    Parameters
    ----------
    label:
        Button text, e.g. "Set Maintenance".
    mutation:
        Dict of field → value to apply to all selected records,
        e.g. ``{"status": "maintenance"}``.
    confirm:
        Optional confirmation prompt shown in the alert bar.
        Use ``{count}`` as a placeholder for the selection size.
    """
    label: str
    mutation: dict[str, Any] = field(default_factory=dict)
    confirm: str | None = None


def build_bulk_toolbar(
    actions: list[BulkAction],
    table_widget,
    engine,
    model_class: type,
    pk_field: str,
    on_complete: Callable[[str], None] | None = None,
):
    """
    Return a Panel Row of bulk-action buttons wired to *table_widget*.

    Buttons are disabled until at least one row is selected.
    On click, the mutation is applied to all selected rows and
    *on_complete* is called with a status message.

    Parameters
    ----------
    actions:
        List of :class:`BulkAction` objects from ViewSpec.
    table_widget:
        A ``panel.widgets.Tabulator`` instance.
    engine:
        SQLAlchemy engine used by the model's session.
    model_class:
        The SQLModel class whose rows are being mutated.
    pk_field:
        Name of the primary key column in the table data.
    on_complete:
        Called with a summary string after a successful mutation
        (or an error message on failure).
    """
    import panel as pn
    from sqlmodel import Session

    if not actions:
        return pn.Row()

    btns: list = []

    for action in actions:
        btn = pn.widgets.Button(
            name=action.label, button_type="warning", width=150, disabled=True
        )

        # Use a factory to capture *action* and *btn* per iteration
        def _make_handler(a: BulkAction, b):
            def handler(event):
                sel = table_widget.selection
                if not sel:
                    return
                ids = [
                    table_widget.value.iloc[i][pk_field]
                    for i in sel
                    if i < len(table_widget.value)
                ]
                if not ids:
                    return
                try:
                    with Session(engine) as session:
                        for rid in ids:
                            record = session.get(model_class, rid)
                            if record:
                                for k, v in a.mutation.items():
                                    setattr(record, k, v)
                                session.add(record)
                        session.commit()
                    msg = (
                        a.confirm.format(count=len(ids))
                        if a.confirm
                        else f"{len(ids)} record(s) updated."
                    )
                    if on_complete:
                        on_complete(msg)
                except Exception as exc:
                    if on_complete:
                        on_complete(f"Bulk update failed: {exc}")

            return handler

        btn.on_click(_make_handler(action, btn))
        btns.append(btn)

    # Enable / disable all buttons based on selection
    def _on_selection(event):
        has_sel = bool(table_widget.selection)
        for b in btns:
            b.disabled = not has_sel

    table_widget.param.watch(_on_selection, "selection")

    return pn.Row(
        pn.pane.Markdown("**Bulk actions:**", align="center"),
        *btns,
        margin=(0, 0, 5, 0),
    )
