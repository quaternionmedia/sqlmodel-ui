"""
layout.py — Page chrome, navigation, and theming (Phase 5)

Generates sidebar nav from all registered models, breadcrumb trails
for relationship traversal, and configurable light/dark themes.
"""
from __future__ import annotations

from typing import Any


def build_nav_sidebar(
    prefix: str = "",
    active_model: str | None = None,
    home_url: str | None = None,
    extra_links: list[tuple[str, str]] | None = None,
) -> Any:
    """
    Return a Panel Column containing navigation links to all registered models.

    Parameters
    ----------
    prefix:         URL prefix prepended to each model link.
    active_model:   model_name of the currently viewed model.  That row
                    is rendered in bold to indicate the active page.
    home_url:       Optional URL for a "Home" link shown at the top of the
                    sidebar (e.g. ``"/ui"``).
    extra_links:    Optional list of ``(label, url)`` tuples added after the
                    home link and before the models list.

    Called by panel_app.py when building the FastListTemplate sidebar.
    """
    import panel as pn
    from sqlmodel_ui import registry

    col_items: list[Any] = []

    # --- Top navigation: home + extra links ---------------------------------
    top_parts: list[str] = []
    if home_url:
        top_parts.append(f"[&#8962; Home]({home_url})")
    if extra_links:
        for label, url in extra_links:
            top_parts.append(f"[{label}]({url})")
    if top_parts:
        col_items.append(
            pn.pane.Markdown(
                " &nbsp;·&nbsp; ".join(top_parts),
                sizing_mode="stretch_width",
                styles={"font-size": "0.88em", "margin-bottom": "0.5rem"},
            )
        )

    # --- Model list ---------------------------------------------------------
    regs = registry.all_registrations()
    if not regs:
        col_items.append(pn.pane.Markdown("_No models registered._"))
        return pn.Column(*col_items, sizing_mode="stretch_width")

    items = []
    for reg in regs:
        name = reg.meta.model_name
        label = name.replace("_", " ").title()
        url = f"{prefix}/ui/{name}"
        field_count = len(reg.meta.data_fields)
        if name == active_model:
            items.append(f"- **[{label}]({url})** _{field_count} fields_")
        else:
            items.append(f"- [{label}]({url})")

    nav_md = "### Models\n\n" + "\n".join(items)
    col_items.append(pn.pane.Markdown(nav_md, sizing_mode="stretch_width"))

    return pn.Column(*col_items, sizing_mode="stretch_width")


def build_breadcrumb(path: list[tuple[str, str]]) -> Any:
    """
    Return a Panel pane showing a breadcrumb trail.

    Parameters
    ----------
    path:   List of ``(label, url)`` tuples from root → current page.

    Example::

        breadcrumb = build_breadcrumb([
            ("Servers", "/ui/server"),
            ("web-01", "/ui/server/1"),
        ])

    The last entry is rendered in bold (current page).
    """
    import panel as pn

    if not path:
        return pn.pane.Markdown("")

    parts = []
    for i, (label, url) in enumerate(path):
        if i == len(path) - 1:
            parts.append(f"**{label}**")
        else:
            parts.append(f"[{label}]({url})")

    crumbs = " / ".join(parts)
    return pn.pane.Markdown(
        crumbs,
        sizing_mode="stretch_width",
        styles={"font-size": "0.9em", "color": "#5f6368"},
    )


def build_page_header(
    title: str,
    subtitle: str | None = None,
    breadcrumb_path: list[tuple[str, str]] | None = None,
) -> Any:
    """
    Return a Panel Column with a page title, optional subtitle, and
    optional breadcrumb trail.

    Useful as the first item in ``FastListTemplate.main``.
    """
    import panel as pn

    items: list[Any] = []

    if breadcrumb_path:
        items.append(build_breadcrumb(breadcrumb_path))

    items.append(
        pn.pane.Markdown(f"## {title}", sizing_mode="stretch_width")
    )

    if subtitle:
        items.append(
            pn.pane.Markdown(
                subtitle,
                sizing_mode="stretch_width",
                styles={"color": "#5f6368"},
            )
        )

    return pn.Column(*items, sizing_mode="stretch_width", margin=(0, 0, 10, 0))
