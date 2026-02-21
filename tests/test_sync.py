"""
tests/test_sync.py — Tests for DataStream, Mutation, and the WS endpoint.

WebSocket tests use starlette.testclient.TestClient (synchronous) since it
manages its own event loop internally.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from sqlmodel import Field, Session, SQLModel, create_engine

from sqlmodel_ui import mount, register
from sqlmodel_ui.sync import DataStream, Mutation


# ---------------------------------------------------------------------------
# Test model
# ---------------------------------------------------------------------------

class Item(SQLModel, table=True):
    __table_args__ = {"extend_existing": True}
    id: int | None = Field(default=None, primary_key=True)
    name: str
    count: int = 0
    active: bool = True


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def item_engine():
    from sqlalchemy.pool import StaticPool
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        echo=False,
    )
    SQLModel.metadata.create_all(eng)
    return eng


@pytest.fixture()
def seeded_item_engine(item_engine):
    """Engine with two Item rows; returns (engine, [id1, id2])."""
    with Session(item_engine) as session:
        a = Item(name="Alpha", count=10, active=True)
        b = Item(name="Beta",  count=20, active=False)
        session.add_all([a, b])
        session.commit()
        session.refresh(a)
        session.refresh(b)
        ids = [a.id, b.id]
    return item_engine, ids


@pytest.fixture()
def item_app(seeded_item_engine):
    """FastAPI app with Item registered and all sqlmodel-ui routes mounted."""
    engine, ids = seeded_item_engine
    app = FastAPI()
    register(Item, engine=engine)
    mount(app)
    return app, engine, ids


# ---------------------------------------------------------------------------
# Mutation.apply — create
# ---------------------------------------------------------------------------

def test_mutation_create(item_engine):
    register(Item, engine=item_engine)
    m = Mutation("create", None, {"name": "Gamma", "count": 5})
    record = m.apply(Item, item_engine)
    assert record.name == "Gamma"
    assert record.count == 5
    assert record.id is not None


def test_mutation_create_persists(item_engine):
    from sqlmodel import select
    register(Item, engine=item_engine)
    Mutation("create", None, {"name": "Delta", "count": 99}).apply(Item, item_engine)
    with Session(item_engine) as session:
        result = session.exec(select(Item).where(Item.name == "Delta")).first()
    assert result is not None
    assert result.count == 99


# ---------------------------------------------------------------------------
# Mutation.apply — update
# ---------------------------------------------------------------------------

def test_mutation_update(seeded_item_engine):
    engine, ids = seeded_item_engine
    m = Mutation("update", ids[0], {"count": 999})
    record = m.apply(Item, engine)
    assert record.count == 999


def test_mutation_update_missing_record(seeded_item_engine):
    engine, _ = seeded_item_engine
    m = Mutation("update", 9999, {"count": 1})
    with pytest.raises(ValueError, match="not found"):
        m.apply(Item, engine)


def test_mutation_update_requires_record_id(item_engine):
    m = Mutation("update", None, {"count": 1})
    with pytest.raises(ValueError, match="record_id is required"):
        m.apply(Item, item_engine)


# ---------------------------------------------------------------------------
# Mutation.apply — delete
# ---------------------------------------------------------------------------

def test_mutation_delete(seeded_item_engine):
    engine, ids = seeded_item_engine
    result = Mutation("delete", ids[0], {}).apply(Item, engine)
    assert result is None
    from sqlmodel import select
    with Session(engine) as session:
        remaining = session.exec(select(Item)).all()
    assert len(remaining) == 1
    assert remaining[0].id == ids[1]


def test_mutation_delete_missing_record(seeded_item_engine):
    engine, _ = seeded_item_engine
    with pytest.raises(ValueError, match="not found"):
        Mutation("delete", 9999, {}).apply(Item, engine)


def test_mutation_delete_requires_record_id(item_engine):
    with pytest.raises(ValueError, match="record_id is required"):
        Mutation("delete", None, {}).apply(Item, item_engine)


# ---------------------------------------------------------------------------
# Mutation — invalid operation
# ---------------------------------------------------------------------------

def test_mutation_invalid_operation():
    with pytest.raises(ValueError, match="Invalid mutation operation"):
        Mutation("upsert", 1, {})


# ---------------------------------------------------------------------------
# Mutation — readonly_fields respected
# ---------------------------------------------------------------------------

def test_mutation_respects_readonly_fields(seeded_item_engine):
    from sqlmodel_ui.viewspec import ViewSpec
    engine, ids = seeded_item_engine
    vs = ViewSpec(readonly_fields=["count"])
    # Attempt to change count via a mutation with readonly spec
    m = Mutation("update", ids[0], {"name": "Changed", "count": 9999})
    record = m.apply(Item, engine, view_spec=vs)
    # name updated, count unchanged
    assert record.name == "Changed"
    assert record.count == 10   # original value


# ---------------------------------------------------------------------------
# DataStream — snapshot
# ---------------------------------------------------------------------------

def test_datastream_snapshot(item_app):
    _, engine, ids = item_app
    from sqlmodel_ui import registry
    from sqlmodel_ui.sync import _get_or_create_stream
    reg = registry.get("item")
    stream = _get_or_create_stream(reg)
    snap = stream._take_snapshot()
    assert len(snap) == 2
    assert ids[0] in snap
    assert snap[ids[0]]["name"] == "Alpha"
    assert snap[ids[0]]["count"] == 10


def test_datastream_snapshot_empty(item_engine):
    register(Item, engine=item_engine)
    from sqlmodel_ui import registry
    from sqlmodel_ui.sync import _get_or_create_stream
    reg = registry.get("item")
    stream = _get_or_create_stream(reg)
    assert stream._take_snapshot() == {}


# ---------------------------------------------------------------------------
# DataStream — diff
# ---------------------------------------------------------------------------

def test_diff_update(item_app):
    _, engine, ids = item_app
    from sqlmodel_ui import registry
    from sqlmodel_ui.sync import _get_or_create_stream
    reg = registry.get("item")
    stream = _get_or_create_stream(reg)
    old_snap = stream._take_snapshot()
    stream._snapshot = old_snap

    new_snap = {k: dict(v) for k, v in old_snap.items()}
    new_snap[ids[0]]["count"] = 999

    patches = stream._compute_diff(new_snap)
    assert len(patches) == 1
    assert patches[0]["op"] == "update"
    assert patches[0]["id"] == ids[0]
    assert patches[0]["changes"]["count"] == 999


def test_diff_create(item_app):
    _, engine, ids = item_app
    from sqlmodel_ui import registry
    from sqlmodel_ui.sync import _get_or_create_stream
    reg = registry.get("item")
    stream = _get_or_create_stream(reg)
    old_snap = stream._take_snapshot()
    stream._snapshot = old_snap

    new_snap = dict(old_snap)
    new_snap[99] = {"id": 99, "name": "New", "count": 5, "active": True}

    patches = stream._compute_diff(new_snap)
    creates = [p for p in patches if p["op"] == "create"]
    assert len(creates) == 1
    assert creates[0]["id"] == 99


def test_diff_delete(item_app):
    _, engine, ids = item_app
    from sqlmodel_ui import registry
    from sqlmodel_ui.sync import _get_or_create_stream
    reg = registry.get("item")
    stream = _get_or_create_stream(reg)
    old_snap = stream._take_snapshot()
    stream._snapshot = old_snap

    new_snap = {k: v for k, v in old_snap.items() if k != ids[0]}

    patches = stream._compute_diff(new_snap)
    deletes = [p for p in patches if p["op"] == "delete"]
    assert len(deletes) == 1
    assert deletes[0]["id"] == ids[0]


def test_diff_no_change(item_app):
    _, engine, ids = item_app
    from sqlmodel_ui import registry
    from sqlmodel_ui.sync import _get_or_create_stream
    reg = registry.get("item")
    stream = _get_or_create_stream(reg)
    snap = stream._take_snapshot()
    stream._snapshot = snap
    assert stream._compute_diff(dict(snap)) == []


# ---------------------------------------------------------------------------
# WebSocket endpoint — snapshot on connect
# ---------------------------------------------------------------------------

def test_ws_snapshot(item_app):
    from starlette.testclient import TestClient
    app, _, ids = item_app
    with TestClient(app) as client:
        with client.websocket_connect("/ws/ui/item") as ws:
            msg = ws.receive_json()
    assert msg["type"] == "snapshot"
    assert msg["model"] == "item"
    assert len(msg["data"]) == 2


def test_ws_snapshot_field_values(item_app):
    from starlette.testclient import TestClient
    app, _, ids = item_app
    with TestClient(app) as client:
        with client.websocket_connect("/ws/ui/item") as ws:
            msg = ws.receive_json()
    names = {r["name"] for r in msg["data"]}
    assert names == {"Alpha", "Beta"}


# ---------------------------------------------------------------------------
# WebSocket endpoint — unknown model
# ---------------------------------------------------------------------------

def test_ws_unknown_model(item_app):
    from starlette.testclient import TestClient
    app, _, _ = item_app
    with TestClient(app) as client:
        with pytest.raises(Exception):
            with client.websocket_connect("/ws/ui/nonexistent") as ws:
                ws.receive_json()


# ---------------------------------------------------------------------------
# WebSocket endpoint — create mutation
# ---------------------------------------------------------------------------

def test_ws_create_mutation(item_app):
    from starlette.testclient import TestClient
    app, engine, _ = item_app
    with TestClient(app) as client:
        with client.websocket_connect("/ws/ui/item") as ws:
            ws.receive_json()  # snapshot
            ws.send_json({"op": "create", "data": {"name": "NewItem", "count": 7}})
            patch_msg = ws.receive_json()

    assert patch_msg["type"] == "patch"
    creates = [p for p in patch_msg["patches"] if p["op"] == "create"]
    assert len(creates) == 1
    assert creates[0]["data"]["name"] == "NewItem"

    # Verify persisted to DB
    from sqlmodel import select
    with Session(engine) as session:
        item = session.exec(select(Item).where(Item.name == "NewItem")).first()
    assert item is not None
    assert item.count == 7


# ---------------------------------------------------------------------------
# WebSocket endpoint — update mutation
# ---------------------------------------------------------------------------

def test_ws_update_mutation(item_app):
    from starlette.testclient import TestClient
    app, engine, ids = item_app
    with TestClient(app) as client:
        with client.websocket_connect("/ws/ui/item") as ws:
            ws.receive_json()  # snapshot
            ws.send_json({"op": "update", "id": ids[0], "changes": {"count": 42}})
            patch_msg = ws.receive_json()

    assert patch_msg["type"] == "patch"
    updates = [p for p in patch_msg["patches"] if p["op"] == "update"]
    assert any(u["changes"].get("count") == 42 for u in updates)


# ---------------------------------------------------------------------------
# WebSocket endpoint — delete mutation
# ---------------------------------------------------------------------------

def test_ws_delete_mutation(item_app):
    from starlette.testclient import TestClient
    app, engine, ids = item_app
    with TestClient(app) as client:
        with client.websocket_connect("/ws/ui/item") as ws:
            ws.receive_json()  # snapshot
            ws.send_json({"op": "delete", "id": ids[0]})
            patch_msg = ws.receive_json()

    assert patch_msg["type"] == "patch"
    deletes = [p for p in patch_msg["patches"] if p["op"] == "delete"]
    assert len(deletes) == 1
    assert deletes[0]["id"] == ids[0]


# ---------------------------------------------------------------------------
# WebSocket endpoint — error handling
# ---------------------------------------------------------------------------

def test_ws_invalid_json(item_app):
    from starlette.testclient import TestClient
    app, _, _ = item_app
    with TestClient(app) as client:
        with client.websocket_connect("/ws/ui/item") as ws:
            ws.receive_json()  # snapshot
            ws.send_text("not valid json {{{")
            err = ws.receive_json()
    assert err["type"] == "error"


def test_ws_unknown_op(item_app):
    from starlette.testclient import TestClient
    app, _, _ = item_app
    with TestClient(app) as client:
        with client.websocket_connect("/ws/ui/item") as ws:
            ws.receive_json()  # snapshot
            ws.send_json({"op": "upsert", "data": {}})
            err = ws.receive_json()
    assert err["type"] == "error"
    assert "upsert" in err["message"]


def test_ws_update_missing_record(item_app):
    from starlette.testclient import TestClient
    app, _, _ = item_app
    with TestClient(app) as client:
        with client.websocket_connect("/ws/ui/item") as ws:
            ws.receive_json()  # snapshot
            ws.send_json({"op": "update", "id": 9999, "changes": {"count": 1}})
            err = ws.receive_json()
    assert err["type"] == "error"
    assert err["code"] == 404


# ---------------------------------------------------------------------------
# notify() integration
# ---------------------------------------------------------------------------

def test_notify_queues_ids(item_app):
    from sqlmodel_ui import events, notify
    _, engine, ids = item_app
    notify(Item, ids[0])
    # notify stores in _pending_notifications (immediate push will clear it,
    # but in sync context it's stored)
    # Just verify the function doesn't raise
