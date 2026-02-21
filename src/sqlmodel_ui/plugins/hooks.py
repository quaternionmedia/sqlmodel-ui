"""
plugins/hooks.py — Lifecycle hook definitions (Phase 6)

Plugins and consumers can register handlers for framework-level events
(distinct from model-level data events in events.py).

Framework lifecycle hooks:
    on_mount       — fired when mount() completes
    on_register    — fired when register() is called for each model
    on_request     — fired before each UI or API request
    on_render      — fired before each Panel view renders

Phase 6 Status: STUB
"""
from __future__ import annotations

from collections import defaultdict
from typing import Callable

_hooks: dict[str, list[Callable]] = defaultdict(list)

VALID_HOOKS = frozenset(["on_mount", "on_register", "on_request", "on_render"])


def register_hook(event: str, func: Callable) -> None:
    """Register *func* as a handler for lifecycle *event*."""
    if event not in VALID_HOOKS:
        raise ValueError(f"Unknown lifecycle hook '{event}'. Valid: {sorted(VALID_HOOKS)}")
    _hooks[event].append(func)


def fire_hook(event: str, **kwargs) -> None:
    """Fire all handlers registered for *event*, passing **kwargs**."""
    for handler in _hooks.get(event, []):
        try:
            handler(**kwargs)
        except Exception:
            import logging
            logging.getLogger(__name__).exception(
                "sqlmodel-ui: exception in lifecycle hook '%s'", handler.__name__
            )
