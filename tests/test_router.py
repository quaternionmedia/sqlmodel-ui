"""
tests/test_router.py — Integration tests for route generation.

Uses httpx.AsyncClient to exercise the data API endpoints without
a running server.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlmodel import Field, Session, SQLModel

from sqlmodel_ui import mount, register


class Widget(SQLModel, table=True):
    __table_args__ = {"extend_existing": True}
    id: int | None = Field(default=None, primary_key=True)
    name: str
    quantity: int = 0
    active: bool = True


@pytest.fixture()
def app_with_widgets(seeded_engine):
    """FastAPI app with Widget registered and mounted."""
    # Re-use the seeded_engine fixture but add Widget rows
    with Session(seeded_engine) as session:
        session.add_all([
            Widget(name="Sprocket", quantity=10, active=True),
            Widget(name="Cog", quantity=5, active=False),
            Widget(name="Gear", quantity=25, active=True),
        ])
        session.commit()

    app = FastAPI()
    register(Widget, engine=seeded_engine)
    mount(app)
    return app


@pytest.fixture()
def app_empty(engine):
    """FastAPI app with Widget registered but no rows."""
    app = FastAPI()
    register(Widget, engine=engine)
    mount(app)
    return app


# ---------------------------------------------------------------------------
# List endpoint
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_list_returns_200(app_with_widgets):
    async with AsyncClient(transport=ASGITransport(app=app_with_widgets), base_url="http://test") as client:
        resp = await client.get("/api/ui/widget")
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_list_returns_data(app_with_widgets):
    async with AsyncClient(transport=ASGITransport(app=app_with_widgets), base_url="http://test") as client:
        resp = await client.get("/api/ui/widget")
    body = resp.json()
    assert "data" in body
    assert "total" in body
    assert body["total"] == 3
    assert len(body["data"]) == 3


@pytest.mark.asyncio
async def test_list_pagination(app_with_widgets):
    async with AsyncClient(transport=ASGITransport(app=app_with_widgets), base_url="http://test") as client:
        resp = await client.get("/api/ui/widget?page=1&page_size=2")
    body = resp.json()
    assert body["page"] == 1
    assert body["page_size"] == 2
    assert len(body["data"]) == 2
    assert body["pages"] == 2


@pytest.mark.asyncio
async def test_list_empty_model(app_empty):
    async with AsyncClient(transport=ASGITransport(app=app_empty), base_url="http://test") as client:
        resp = await client.get("/api/ui/widget")
    body = resp.json()
    assert resp.status_code == 200
    assert body["total"] == 0
    assert body["data"] == []


@pytest.mark.asyncio
async def test_list_unknown_model(app_empty):
    async with AsyncClient(transport=ASGITransport(app=app_empty), base_url="http://test") as client:
        resp = await client.get("/api/ui/nonexistent")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Single-record endpoint
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_record(app_with_widgets):
    async with AsyncClient(transport=ASGITransport(app=app_with_widgets), base_url="http://test") as client:
        list_resp = await client.get("/api/ui/widget")
        first_id = list_resp.json()["data"][0]["id"]
        resp = await client.get(f"/api/ui/widget/{first_id}")
    assert resp.status_code == 200
    body = resp.json()
    assert "name" in body
    assert "quantity" in body


@pytest.mark.asyncio
async def test_get_missing_record(app_with_widgets):
    async with AsyncClient(transport=ASGITransport(app=app_with_widgets), base_url="http://test") as client:
        resp = await client.get("/api/ui/widget/9999")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Create endpoint
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_create_record(app_empty):
    async with AsyncClient(transport=ASGITransport(app=app_empty), base_url="http://test") as client:
        resp = await client.post("/api/ui/widget", json={"name": "Bolt", "quantity": 100})
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "created"
    assert "id" in body


@pytest.mark.asyncio
async def test_create_persists(app_empty):
    async with AsyncClient(transport=ASGITransport(app=app_empty), base_url="http://test") as client:
        await client.post("/api/ui/widget", json={"name": "Nut", "quantity": 50})
        resp = await client.get("/api/ui/widget")
    assert resp.json()["total"] == 1


# ---------------------------------------------------------------------------
# Update endpoint
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_update_record(app_with_widgets):
    async with AsyncClient(transport=ASGITransport(app=app_with_widgets), base_url="http://test") as client:
        list_resp = await client.get("/api/ui/widget")
        first_id = list_resp.json()["data"][0]["id"]
        resp = await client.put(f"/api/ui/widget/{first_id}", json={"quantity": 999})
    assert resp.status_code == 200
    assert resp.json()["status"] == "updated"


@pytest.mark.asyncio
async def test_update_missing_record(app_with_widgets):
    async with AsyncClient(transport=ASGITransport(app=app_with_widgets), base_url="http://test") as client:
        resp = await client.put("/api/ui/widget/9999", json={"quantity": 1})
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Delete endpoint
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_delete_record(app_with_widgets):
    async with AsyncClient(transport=ASGITransport(app=app_with_widgets), base_url="http://test") as client:
        list_resp = await client.get("/api/ui/widget")
        first_id = list_resp.json()["data"][0]["id"]
        del_resp = await client.delete(f"/api/ui/widget/{first_id}")
        list_resp2 = await client.get("/api/ui/widget")
    assert del_resp.status_code == 204
    assert list_resp2.json()["total"] == 2


@pytest.mark.asyncio
async def test_delete_missing_record(app_with_widgets):
    async with AsyncClient(transport=ASGITransport(app=app_with_widgets), base_url="http://test") as client:
        resp = await client.delete("/api/ui/widget/9999")
    assert resp.status_code == 404
