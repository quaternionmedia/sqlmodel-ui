"""
views/base.py — BaseView contract

All views (built-in and third-party) must subclass BaseView.
The same contract is available to plugin authors — nothing is special-cased.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from sqlmodel_ui.bridge import ModelMeta


class BaseView(ABC):
    """
    Abstract base for all sqlmodel-ui views.

    Subclass this to create custom views (kanban, timeline, etc.).
    Register your view via ``ViewSpec(views=[..., MyView()])``.

    Required:
        name        — unique string identifier for this view type
        render()    — return a Panel Viewable for the given data
        on_mutation() — called by the sync engine when a record changes

    Optional:
        get_config()  — return a dict of view-level config for the client
    """

    #: Unique short name used in URL query params (e.g. ?view=kanban)
    name: str = "base"

    def __init__(self, meta: ModelMeta) -> None:
        self.meta = meta

    @abstractmethod
    def render(self, data: list[dict[str, Any]]):
        """
        Build and return a Panel Viewable representing *data*.

        *data* is a list of dicts — one dict per row, keyed by field name.
        This method is called once on initial load and again after any
        DataStream patch arrives.
        """
        ...

    def on_mutation(self, record_id: Any, changes: dict[str, Any]) -> None:
        """
        Called by the sync engine whenever a record covered by this view
        is created, updated, or deleted.

        *record_id* is the primary-key value of the affected record.
        *changes* is a dict of ``{field_name: new_value}`` for the changed
        fields only (or ``None`` for deletions).

        The default implementation does nothing; override to provide
        fine-grained incremental updates instead of a full re-render.
        """

    def get_config(self) -> dict[str, Any]:
        """
        Return a JSON-serialisable dict of view-level configuration.
        Included in the Panel app's initial state.
        """
        return {"view": self.name, "model": self.meta.model_name}
