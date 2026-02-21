"""
sqlmodel-ui Plugin Example
====================

Demonstrates the Phase 6 plugin system:

  1. A custom view (KanbanView) — renders records as a kanban board grouped
     by a status/category field, built on BaseView.

  2. A custom widget (priority_badge) — renders a "priority" field as a
     colour-coded HTML badge, registered via register_widget().

  3. A PluginSpec that bundles both components and a lifecycle hook, loaded
     via mount(plugins=[my_plugin]).

  4. A model-scoped data hook wired through PluginSpec.hooks using the
     "model_name.event" format.

Run directly:
    uvicorn examples.plugin_example.main:app --reload --port 8000

Or use the installed module path:
    uvicorn sqlmodel_ui._examples.plugin_example.main:app --reload --port 8000
"""
from __future__ import annotations

import datetime
import random

from fastapi import FastAPI
from sqlmodel import Field, Session, SQLModel, create_engine

from sqlmodel_ui import PluginSpec, mount, on_event, register, register_view, register_widget
from sqlmodel_ui.plugins.hooks import register_hook
from sqlmodel_ui.viewspec import ViewSpec
from sqlmodel_ui.views.base import BaseView


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

DATABASE_URL = "sqlite:///./plugin_example.db"
engine = create_engine(DATABASE_URL, echo=False)


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------

class Ticket(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    title: str
    priority: str = "medium"   # low | medium | high | critical
    status: str = "open"        # open | in_progress | review | done
    assigned_to: str = ""
    created_at: datetime.datetime | None = Field(default=None)


SQLModel.metadata.create_all(engine)


# ---------------------------------------------------------------------------
# Custom view: KanbanView
# ---------------------------------------------------------------------------

class KanbanView(BaseView):
    """
    Renders a list of records as a kanban board grouped by a chosen field.

    Usage in ViewSpec::

        register(Ticket, engine=engine, view=ViewSpec(
            views=["table", KanbanView(meta, group_field="status")],
        ))
    """

    name = "kanban"

    def __init__(self, meta, view_spec=None, group_field: str = "status") -> None:
        super().__init__(meta)
        self.group_field = group_field

    def render(self, data):
        import panel as pn

        groups: dict[str, list[dict]] = {}
        for row in data:
            key = str(row.get(self.group_field, "unknown"))
            groups.setdefault(key, []).append(row)

        if not groups:
            return pn.pane.Markdown("_No records._", sizing_mode="stretch_width")

        columns = []
        for status, rows in groups.items():
            cards = [_ticket_card(r) for r in rows]
            col = pn.Column(
                pn.pane.HTML(
                    f'<div style="font-weight:700;font-size:.9rem;'
                    f'text-transform:uppercase;letter-spacing:.5px;'
                    f'color:#495057;padding:.5rem 0 .3rem">'
                    f'{status} ({len(rows)})</div>'
                ),
                *cards,
                styles={"min-width": "220px", "flex": "1"},
            )
            columns.append(col)

        return pn.Row(
            *columns,
            sizing_mode="stretch_width",
            styles={"gap": "1rem", "align-items": "flex-start"},
        )

    def on_mutation(self, record_id, changes):
        pass  # full rebuild on next render() call


def _ticket_card(row: dict):
    import panel as pn
    priority_colors = {
        "low": "#d1e7dd",
        "medium": "#fff3cd",
        "high": "#ffe5d0",
        "critical": "#f8d7da",
    }
    color = priority_colors.get(row.get("priority", "medium"), "#e9ecef")
    title = row.get("title", "—")
    assigned = row.get("assigned_to") or "unassigned"
    return pn.pane.HTML(
        f'<div style="background:{color};border-radius:6px;padding:.6rem .8rem;'
        f'margin-bottom:.4rem;font-size:.85rem">'
        f'<strong>{title}</strong><br>'
        f'<span style="color:#6c757d;font-size:.78rem">{assigned}</span>'
        f'</div>',
        sizing_mode="stretch_width",
    )


# ---------------------------------------------------------------------------
# Custom widget: priority_badge
# ---------------------------------------------------------------------------

@register_widget("priority_badge")
def priority_badge(value: str, meta) -> object:
    """Renders a priority field as a colour-coded HTML badge."""
    import panel as pn
    colours = {
        "low":      ("background:#d1e7dd;color:#0a3622", "low"),
        "medium":   ("background:#fff3cd;color:#664d03", "medium"),
        "high":     ("background:#ffe5d0;color:#7d3c06", "high"),
        "critical": ("background:#f8d7da;color:#842029", "critical"),
    }
    style, label = colours.get(str(value).lower(), ("background:#e9ecef;color:#495057", str(value)))
    return pn.pane.HTML(
        f'<span style="display:inline-block;padding:.15rem .55rem;border-radius:10px;'
        f'font-size:.75rem;font-weight:600;{style}">{label}</span>'
    )


# ---------------------------------------------------------------------------
# PluginSpec — bundles view + widget + lifecycle hook
# ---------------------------------------------------------------------------

def _on_register_hook(model_class, registration, **kw):
    print(f"[PLUGIN] Model registered: {model_class.__name__}")


def _on_ticket_create(record, changes):
    print(f"[PLUGIN] New ticket #{record.id}: {record.title!r} (priority={record.priority})")


my_plugin = PluginSpec(
    name="kanban-plugin",
    views=[KanbanView],
    # Named widgets can also be bundled; priority_badge is already registered
    # above via @register_widget, so we don't need to list it here.
    widgets=[],
    hooks={
        "on_register": _on_register_hook,
        "ticket.on_after_create": _on_ticket_create,
    },
)


# ---------------------------------------------------------------------------
# FastAPI app + registration
# ---------------------------------------------------------------------------

app = FastAPI(title="sqlmodel-ui Plugin Example")

register(
    Ticket,
    engine=engine,
    view=ViewSpec(
        field_order=["id", "title", "priority", "status", "assigned_to", "created_at"],
        readonly_fields=["id", "created_at"],
        field_widgets={"priority": "priority_badge"},
        views=["table", "kanban"],
        row_actions=["view", "edit", "delete"],
        page_size=25,
    ),
)

mount(app, plugins=[my_plugin])


# ---------------------------------------------------------------------------
# Seed data
# ---------------------------------------------------------------------------

def _seed():
    with Session(engine) as session:
        import sqlmodel
        if session.exec(sqlmodel.select(Ticket)).first():
            return

        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        priorities = ["low", "medium", "high", "critical"]
        statuses = ["open", "in_progress", "review", "done"]
        assignees = ["alice", "bob", "carol", ""]

        tickets = [
            Ticket(
                title=f"Ticket #{i}: {_sample_title(i)}",
                priority=random.choice(priorities),
                status=random.choice(statuses),
                assigned_to=random.choice(assignees),
                created_at=now - datetime.timedelta(hours=random.randint(0, 72)),
            )
            for i in range(1, 21)
        ]
        session.add_all(tickets)
        session.commit()
        print("[SEED] 20 tickets written to plugin_example.db")


def _sample_title(i: int) -> str:
    titles = [
        "Fix login page redirect",
        "Add dark mode toggle",
        "Improve error messages",
        "Database migration script",
        "Update API documentation",
        "Performance optimisation pass",
        "Add unit tests for auth module",
        "Refactor widget registry",
        "Fix mobile layout on iOS",
        "Upgrade dependencies",
    ]
    return titles[i % len(titles)]


_seed()
