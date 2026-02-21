"""
tests/test_events.py — Unit tests for the EventBus.
"""
from __future__ import annotations

import pytest
from sqlmodel import Field, SQLModel

from sqlmodel_ui import events


class Thing(SQLModel):
    id: int | None = Field(default=None, primary_key=True)
    name: str


@pytest.fixture(autouse=True)
def clear_event_handlers():
    """Reset event handlers between tests."""
    events._handlers.clear()
    events._pending_notifications.clear()
    yield
    events._handlers.clear()
    events._pending_notifications.clear()


def test_register_and_fire():
    received = []

    @events.on_event(Thing, "on_after_update")
    def handler(record, changes):
        received.append((record, changes))

    record = Thing(id=1, name="foo")
    events.fire(Thing, "on_after_update", record, {"name": "bar"})

    assert len(received) == 1
    assert received[0][1] == {"name": "bar"}


def test_multiple_handlers_fire_in_order():
    order = []

    @events.on_event(Thing, "on_after_create")
    def first(record, changes):
        order.append("first")

    @events.on_event(Thing, "on_after_create")
    def second(record, changes):
        order.append("second")

    events.fire(Thing, "on_after_create", Thing(id=2, name="x"), {})
    assert order == ["first", "second"]


def test_invalid_event_raises():
    with pytest.raises(ValueError, match="Unknown event"):
        @events.on_event(Thing, "on_invalid_event")
        def handler(record, changes): ...


def test_handler_exception_does_not_propagate():
    """A failing handler must not break the write path."""

    @events.on_event(Thing, "on_after_delete")
    def bad_handler(record, changes):
        raise RuntimeError("handler error")

    # Should not raise
    events.fire(Thing, "on_after_delete", Thing(id=3, name="z"), None)


def test_notify_queues_ids():
    events.notify(Thing, [1, 2, 3])
    pending = events.drain_notifications("thing")
    assert pending == [1, 2, 3]


def test_drain_clears_queue():
    events.notify(Thing, [10])
    events.drain_notifications("thing")
    assert events.drain_notifications("thing") == []
