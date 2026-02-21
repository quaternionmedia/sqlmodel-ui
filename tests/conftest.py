"""
tests/conftest.py — Shared fixtures for sqlmodel-ui tests.
"""
from __future__ import annotations

import pytest
from sqlmodel import Field, Session, SQLModel, create_engine

from sqlmodel_ui import registry as _registry


# ---------------------------------------------------------------------------
# Minimal test model
# ---------------------------------------------------------------------------

class Server(SQLModel, table=True):
    __table_args__ = {"extend_existing": True}
    id: int | None = Field(default=None, primary_key=True)
    hostname: str
    ip_address: str
    status: str = "active"


@pytest.fixture(autouse=True)
def reset_registry():
    """Clear the model registry and sync streams between tests."""
    from sqlmodel_ui import sync as _sync
    _registry.clear()
    _sync.clear()
    yield
    _registry.clear()
    _sync.clear()


@pytest.fixture()
def engine():
    """In-memory SQLite engine with test tables created."""
    eng = create_engine("sqlite:///:memory:", echo=False)
    SQLModel.metadata.create_all(eng)
    return eng


@pytest.fixture()
def seeded_engine(engine):
    """Engine with a few Server rows pre-inserted."""
    with Session(engine) as session:
        session.add_all([
            Server(hostname="web-01", ip_address="10.0.0.1", status="active"),
            Server(hostname="web-02", ip_address="10.0.0.2", status="active"),
            Server(hostname="db-01",  ip_address="10.0.0.10", status="maintenance"),
        ])
        session.commit()
    return engine
