"""
events.py — EventBus for model lifecycle hooks

Model-scoped pub/sub. Consumers register hooks via the ``@on_event()``
decorator. The sync engine (Phase 3) and router fire these hooks on every
write path — UI, API, or external notify.

Built-in events:
    on_before_create    on_after_create
    on_before_update    on_after_update
    on_before_delete    on_after_delete

Phase 3 adds:
    External write detection → notify() → broadcast to WebSocket clients
"""
from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any, Callable

logger = logging.getLogger(__name__)

# Event store: model_class → event_name → list[handler]
_handlers: dict[type, dict[str, list[Callable]]] = defaultdict(lambda: defaultdict(list))

# WebSocket broadcast queue (Phase 3): model_name → list[record_id]
_pending_notifications: dict[str, list[Any]] = defaultdict(list)

VALID_EVENTS = frozenset(
    [
        "on_before_create",
        "on_after_create",
        "on_before_update",
        "on_after_update",
        "on_before_delete",
        "on_after_delete",
    ]
)


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

def on_event(model_class: type, event: str) -> Callable:
    """
    Decorator factory — register *func* as a handler for *event* on *model_class*.

    Usage::

        @on_event(Server, "on_after_update")
        def my_handler(record: Server, changes: dict):
            ...
    """
    if event not in VALID_EVENTS:
        raise ValueError(
            f"Unknown event '{event}'. Valid events: {sorted(VALID_EVENTS)}"
        )

    def decorator(func: Callable) -> Callable:
        _handlers[model_class][event].append(func)
        logger.debug("sqlmodel-ui: registered %s handler for %s.%s", func.__name__, model_class.__name__, event)
        return func

    return decorator


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

def fire(model_class: type, event: str, record: Any, changes: Any) -> None:
    """
    Fire *event* for *model_class*, calling all registered handlers.

    ``on_before_*`` handler exceptions are **propagated** so that hooks can
    abort writes by raising.  ``on_after_*`` handler exceptions are caught and
    logged to prevent one bad hook from breaking the write path.
    """
    handlers = _handlers.get(model_class, {}).get(event, [])
    is_before = event.startswith("on_before_")
    for handler in handlers:
        if is_before:
            handler(record, changes)  # let the exception propagate — aborts the write
        else:
            try:
                handler(record, changes)
            except Exception:
                logger.exception(
                    "sqlmodel-ui: exception in event handler '%s' for %s.%s",
                    handler.__name__,
                    model_class.__name__,
                    event,
                )


# ---------------------------------------------------------------------------
# External notify (Phase 3 — WebSocket broadcast)
# ---------------------------------------------------------------------------

def notify(model_class: type, record_ids: list[Any]) -> None:
    """
    Queue *record_ids* for broadcast to all connected WebSocket clients
    that are subscribed to *model_class*'s DataStream.

    Phase 3: this will trigger WebSocket push. Phase 1: no-op beyond logging.
    """
    model_name = getattr(model_class, "__name__", str(model_class)).lower()
    _pending_notifications[model_name].extend(record_ids)
    logger.debug("sqlmodel-ui: notify queued for %s ids=%s", model_name, record_ids)
    # Phase 3: wake up the DataStream for this model


def drain_notifications(model_name: str) -> list[Any]:
    """
    Return and clear pending notification IDs for *model_name*.
    Called by the DataStream poll loop (Phase 3).
    """
    ids = _pending_notifications.pop(model_name, [])
    return ids
