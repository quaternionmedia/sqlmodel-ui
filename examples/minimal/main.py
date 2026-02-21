"""
examples/minimal/main.py

The simplest possible sqlmodel-ui integration — ~15 lines of application code.

Run with:
    uvicorn main:app --reload

Then open:
    http://localhost:8000/ui/server      ← Panel table view
    http://localhost:8000/api/ui/server  ← JSON data API
"""
from fastapi import FastAPI
from sqlmodel import Field, Session, SQLModel, create_engine, select

from sqlmodel_ui import mount, register

# ---------------------------------------------------------------------------
# 1. Define your model (unchanged from your existing codebase)
# ---------------------------------------------------------------------------

class Server(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    hostname: str
    ip_address: str
    status: str = "active"


# ---------------------------------------------------------------------------
# 2. Wire up your database and FastAPI app (unchanged)
# ---------------------------------------------------------------------------

engine = create_engine("sqlite:///servers.db", echo=False)
SQLModel.metadata.create_all(engine)

app = FastAPI(title="Server Inventory")


# ---------------------------------------------------------------------------
# 3. Seed some data so the table isn't empty on first run
# ---------------------------------------------------------------------------

def _seed():
    with Session(engine) as session:
        if session.exec(select(Server)).first():
            return
        session.add_all([
            Server(hostname="web-01", ip_address="10.0.0.1", status="active"),
            Server(hostname="web-02", ip_address="10.0.0.2", status="active"),
            Server(hostname="db-01",  ip_address="10.0.0.10", status="active"),
            Server(hostname="cache-01", ip_address="10.0.0.20", status="maintenance"),
            Server(hostname="legacy-01", ip_address="10.0.0.99", status="decommissioned"),
        ])
        session.commit()


_seed()


# ---------------------------------------------------------------------------
# 4. Register and mount — the only two sqlmodel-ui lines
# ---------------------------------------------------------------------------

register(Server, engine=engine)
mount(app)
