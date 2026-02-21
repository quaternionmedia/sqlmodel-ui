"""
widgets/status_badge.py — Enum/status field renderer

Renders string enum values as coloured HTML badges.

Default colour map:
    active / online / ok / approved / running → green
    pending / warning / review               → orange / amber
    error / critical / failed / rejected     → red
    maintenance / paused / archived          → blue-grey
    (anything else)                          → grey
"""
from __future__ import annotations

from sqlmodel_ui.bridge import FieldMeta
from sqlmodel_ui.widgets import register_widget

_COLOUR_MAP: dict[str, str] = {
    # Green
    "active": "#2e7d32",
    "online": "#2e7d32",
    "ok": "#2e7d32",
    "approved": "#2e7d32",
    "running": "#2e7d32",
    "resolved": "#2e7d32",
    "deployed": "#2e7d32",
    "healthy": "#2e7d32",
    # Orange / amber
    "pending": "#f57c00",
    "warning": "#f57c00",
    "review": "#f57c00",
    "in_review": "#f57c00",
    "processing": "#f57c00",
    # Red
    "error": "#c62828",
    "critical": "#c62828",
    "failed": "#c62828",
    "rejected": "#c62828",
    "down": "#c62828",
    "unavailable": "#c62828",
    # Blue-grey
    "maintenance": "#546e7a",
    "paused": "#546e7a",
    "archived": "#546e7a",
    "inactive": "#546e7a",
    "decommissioned": "#546e7a",
}

_BADGE_STYLE = (
    "display:inline-block;"
    "padding:2px 8px;"
    "border-radius:12px;"
    "font-size:0.8em;"
    "font-weight:600;"
    "color:#fff;"
    "background:{colour};"
)


@register_widget("status_badge")
def status_badge(value: str, meta: FieldMeta):
    """Render *value* as a coloured HTML badge."""
    import panel as pn

    colour = _COLOUR_MAP.get(str(value).lower(), "#757575")
    style = _BADGE_STYLE.format(colour=colour)
    html = f'<span style="{style}">{value}</span>'
    return pn.pane.HTML(html, width=120)
