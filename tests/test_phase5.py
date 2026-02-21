"""
tests/test_phase5.py — Phase 5 feature tests

Covers:
- Filter bar widget type selection
- ConflictPolicy.REJECT_STALE raises ConflictError
- updated_at auto-stamp on create and update
- ChartView render with / without ChartSpecs
- Search widget filters string columns
- Server-side REST field filtering (GET /api/ui/{model}?field=val)
"""
from __future__ import annotations

import datetime

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlmodel import Field, Session, SQLModel, create_engine
from sqlalchemy.pool import StaticPool

from sqlmodel_ui import mount, register
from sqlmodel_ui.bridge import ModelMeta, build_model_meta as bridge_model
from sqlmodel_ui.sync import ConflictError, Mutation
from sqlmodel_ui.viewspec import ChartSpec, ConflictPolicy, ViewSpec


# ---------------------------------------------------------------------------
# Test models
# ---------------------------------------------------------------------------

class Product(SQLModel, table=True):
    __table_args__ = {"extend_existing": True}
    id: int | None = Field(default=None, primary_key=True)
    name: str
    category: str = "general"
    price: float = 0.0
    in_stock: bool = True
    updated_at: datetime.datetime | None = Field(default=None)


class SimpleItem(SQLModel, table=True):
    __table_args__ = {"extend_existing": True}
    id: int | None = Field(default=None, primary_key=True)
    title: str
    score: int = 0


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def product_engine():
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        echo=False,
    )
    SQLModel.metadata.create_all(eng)
    return eng


@pytest.fixture()
def seeded_product_engine(product_engine):
    with Session(product_engine) as session:
        session.add_all([
            Product(name="Widget A", category="hardware", price=9.99,  in_stock=True),
            Product(name="Widget B", category="hardware", price=4.99,  in_stock=False),
            Product(name="Gadget X", category="software", price=29.99, in_stock=True),
        ])
        session.commit()
    return product_engine


@pytest.fixture()
def simple_engine():
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        echo=False,
    )
    SQLModel.metadata.create_all(eng)
    return eng


@pytest.fixture()
def product_meta(seeded_product_engine):
    return bridge_model(Product)


@pytest.fixture()
def app_with_products(seeded_product_engine):
    app = FastAPI()
    register(Product, engine=seeded_product_engine)
    mount(app)
    return app


@pytest.fixture()
def app_with_simple(simple_engine):
    with Session(simple_engine) as session:
        session.add_all([
            SimpleItem(title="Alpha", score=10),
            SimpleItem(title="Beta",  score=20),
            SimpleItem(title="Gamma", score=30),
        ])
        session.commit()
    app = FastAPI()
    register(SimpleItem, engine=simple_engine)
    mount(app)
    return app


# ---------------------------------------------------------------------------
# Filter bar widget type selection
# ---------------------------------------------------------------------------

class TestFilterBarWidgetTypes:
    """Verify build_filter_bar produces the expected widget types."""

    def _make_table_widget(self, product_meta, seeded_product_engine):
        """Return a real Tabulator widget with seeded data."""
        from sqlmodel_ui.views.table import TableView
        import pandas as pd
        from sqlmodel import Session, select

        with Session(seeded_product_engine) as session:
            records = session.exec(select(Product)).all()
        data = [
            {f.name: getattr(r, f.name) for f in product_meta.data_fields}
            for r in records
        ]
        tv = TableView(product_meta)
        widget = tv.render(data)
        return widget

    def test_bool_field_gets_select(self, product_meta, seeded_product_engine):
        import panel as pn
        from sqlmodel_ui.widgets.filters import build_filter_bar

        tw = self._make_table_widget(product_meta, seeded_product_engine)
        bar = build_filter_bar(product_meta, ViewSpec(), tw)

        select_widgets = [
            w for w in bar.objects[0] if isinstance(w, pn.widgets.Select)
        ] if bar.objects else []
        # in_stock is bool → Select with Any/Yes/No
        bool_selects = [
            w for w in select_widgets if "Any" in (w.options or [])
        ]
        assert bool_selects, "Bool field should get a Select widget with 'Any' option"

    def test_float_field_gets_range_slider(self, product_meta, seeded_product_engine):
        import panel as pn
        from sqlmodel_ui.widgets.filters import build_filter_bar

        tw = self._make_table_widget(product_meta, seeded_product_engine)
        bar = build_filter_bar(product_meta, ViewSpec(), tw)

        sliders = [
            w for row in bar.objects for w in (row if hasattr(row, "__iter__") else [row])
            if isinstance(w, pn.widgets.RangeSlider)
        ] if bar.objects else []
        assert sliders, "Float field (price) should get a RangeSlider widget"

    def test_no_filterable_fields_returns_empty_column(self):
        """A model with only PK fields should produce an empty filter bar."""
        import panel as pn
        from sqlmodel_ui.widgets.filters import build_filter_bar

        class OnlyPK(SQLModel, table=True):
            __table_args__ = {"extend_existing": True}
            id: int | None = Field(default=None, primary_key=True)

        eng = create_engine("sqlite:///:memory:", echo=False)
        SQLModel.metadata.create_all(eng)
        meta = bridge_model(OnlyPK)

        from sqlmodel_ui.views.table import TableView
        tw = TableView(meta).render([])
        bar = build_filter_bar(meta, ViewSpec(), tw)
        assert not bar.objects


# ---------------------------------------------------------------------------
# ConflictPolicy.REJECT_STALE
# ---------------------------------------------------------------------------

class TestConflictPolicy:

    def test_reject_stale_raises_conflict_error(self, product_engine):
        """Mutation.apply raises ConflictError when updated_at is stale."""
        with Session(product_engine) as session:
            p = Product(name="Conflict Test", updated_at=datetime.datetime(2024, 1, 1))
            session.add(p)
            session.commit()
            session.refresh(p)
            pid = p.id

        vs = ViewSpec(conflict_policy=ConflictPolicy.REJECT_STALE)
        stale_ts = datetime.datetime(2023, 1, 1).isoformat()

        mutation = Mutation(
            operation="update",
            record_id=pid,
            changes={"name": "New Name", "updated_at": stale_ts},
        )
        with pytest.raises(ConflictError):
            mutation.apply(Product, product_engine, vs)

    def test_reject_stale_passes_when_ts_matches(self, product_engine):
        """Mutation.apply succeeds when updated_at matches the server record."""
        server_ts = datetime.datetime(2024, 6, 15, 12, 0, 0)
        with Session(product_engine) as session:
            p = Product(name="Good Timestamp", updated_at=server_ts)
            session.add(p)
            session.commit()
            session.refresh(p)
            pid = p.id

        vs = ViewSpec(conflict_policy=ConflictPolicy.REJECT_STALE)
        mutation = Mutation(
            operation="update",
            record_id=pid,
            changes={"name": "Updated", "updated_at": str(server_ts)},
        )
        record = mutation.apply(Product, product_engine, vs)
        assert record.name == "Updated"

    def test_last_write_wins_never_raises(self, product_engine):
        """Default LAST_WRITE_WINS policy never raises ConflictError."""
        with Session(product_engine) as session:
            p = Product(name="LWW Test", updated_at=datetime.datetime(2024, 1, 1))
            session.add(p)
            session.commit()
            session.refresh(p)
            pid = p.id

        vs = ViewSpec(conflict_policy=ConflictPolicy.LAST_WRITE_WINS)
        mutation = Mutation(
            operation="update",
            record_id=pid,
            changes={"name": "New Name", "updated_at": "1999-01-01"},
        )
        record = mutation.apply(Product, product_engine, vs)
        assert record.name == "New Name"


# ---------------------------------------------------------------------------
# updated_at auto-stamp
# ---------------------------------------------------------------------------

class TestUpdatedAtAutoStamp:

    def test_create_stamps_updated_at(self, product_engine):
        """Mutation create sets updated_at to now if the field is present and None."""
        mutation = Mutation(
            operation="create",
            record_id=None,
            changes={"name": "Auto Stamp"},
        )
        record = mutation.apply(Product, product_engine)
        assert record.updated_at is not None
        # Should be very recent
        delta = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) - record.updated_at
        assert delta.total_seconds() < 5

    def test_update_stamps_updated_at(self, product_engine):
        """Mutation update always refreshes updated_at."""
        old_ts = datetime.datetime(2020, 1, 1)
        with Session(product_engine) as session:
            p = Product(name="Stamp Test", updated_at=old_ts)
            session.add(p)
            session.commit()
            session.refresh(p)
            pid = p.id

        mutation = Mutation(
            operation="update",
            record_id=pid,
            changes={"name": "Updated Name"},
        )
        record = mutation.apply(Product, product_engine)
        assert record.updated_at is not None
        assert record.updated_at > old_ts

    def test_create_does_not_override_supplied_updated_at(self, product_engine):
        """If updated_at is supplied in changes, it should NOT be auto-stamped over."""
        supplied = datetime.datetime(2025, 3, 15, 10, 0, 0)
        mutation = Mutation(
            operation="create",
            record_id=None,
            changes={"name": "Explicit TS", "updated_at": supplied},
        )
        record = mutation.apply(Product, product_engine)
        # Auto-stamp only triggers when updated_at is None after construction.
        # If the user supplies a value it is set in the constructor, so no auto-stamp.
        assert record.updated_at == supplied


# ---------------------------------------------------------------------------
# ChartView
# ---------------------------------------------------------------------------

class TestChartView:

    def _make_meta(self):
        return bridge_model(Product)

    def test_render_returns_panel_object(self, seeded_product_engine):
        from sqlmodel_ui.views.chart import ChartView

        meta = self._make_meta()
        spec = ChartSpec(x="id", y="price", kind="bar", title="Price Chart")
        cv = ChartView(meta, ViewSpec(charts=[spec]))

        with Session(seeded_product_engine) as session:
            from sqlmodel import select
            records = session.exec(select(Product)).all()
        data = [{f.name: getattr(r, f.name) for f in meta.data_fields} for r in records]

        pane = cv.render(data)
        import panel as pn
        assert isinstance(pane, pn.viewable.Viewable)

    def test_render_empty_data_returns_markdown(self):
        from sqlmodel_ui.views.chart import ChartView
        import panel as pn

        meta = self._make_meta()
        spec = ChartSpec(x="id", y="price")
        cv = ChartView(meta, ViewSpec(charts=[spec]))
        pane = cv.render([])
        # Empty df → "no plottable data" markdown
        assert isinstance(pane, pn.viewable.Viewable)

    def test_render_no_specs_auto_detects(self, seeded_product_engine):
        """Without explicit ChartSpecs, ChartView auto-detects numeric columns."""
        from sqlmodel_ui.views.chart import ChartView
        import panel as pn

        meta = self._make_meta()
        cv = ChartView(meta, ViewSpec())

        with Session(seeded_product_engine) as session:
            from sqlmodel import select
            records = session.exec(select(Product)).all()
        data = [{f.name: getattr(r, f.name) for f in meta.data_fields} for r in records]

        pane = cv.render(data)
        assert isinstance(pane, pn.viewable.Viewable)

    def test_render_line_and_scatter_kinds(self, seeded_product_engine):
        from sqlmodel_ui.views.chart import ChartView
        import panel as pn

        meta = self._make_meta()
        for kind in ("line", "scatter"):
            spec = ChartSpec(x="id", y="price", kind=kind)
            cv = ChartView(meta, ViewSpec(charts=[spec]))

            with Session(seeded_product_engine) as session:
                from sqlmodel import select
                records = session.exec(select(Product)).all()
            data = [{f.name: getattr(r, f.name) for f in meta.data_fields} for r in records]

            pane = cv.render(data)
            assert isinstance(pane, pn.viewable.Viewable)


# ---------------------------------------------------------------------------
# Search widget
# ---------------------------------------------------------------------------

class TestSearchWidget:

    def test_returns_row_for_model_with_string_fields(self):
        import panel as pn
        from sqlmodel_ui.widgets.search import build_search_widget

        meta = bridge_model(Product)
        from sqlmodel_ui.views.table import TableView
        tw = TableView(meta).render([])
        row = build_search_widget(meta, ViewSpec(), tw)
        assert isinstance(row, pn.Row)
        assert row.objects  # should have at least the TextInput

    def test_returns_empty_row_when_no_string_fields(self):
        import panel as pn
        from sqlmodel_ui.widgets.search import build_search_widget

        class NumbersOnly(SQLModel, table=True):
            __table_args__ = {"extend_existing": True}
            id: int | None = Field(default=None, primary_key=True)
            value: float = 0.0

        meta = bridge_model(NumbersOnly)
        from sqlmodel_ui.views.table import TableView
        tw = TableView(meta).render([])
        row = build_search_widget(meta, ViewSpec(), tw)
        # No string fields → empty Row
        assert not row.objects

    def test_filters_dataframe_on_query(self):
        """Searching should narrow down the Tabulator value."""
        import pandas as pd
        import panel as pn
        from sqlmodel_ui.widgets.search import build_search_widget

        meta = bridge_model(SimpleItem)
        from sqlmodel_ui.views.table import TableView
        full_data = [
            {"id": 1, "title": "Alpha", "score": 10},
            {"id": 2, "title": "Beta",  "score": 20},
            {"id": 3, "title": "Gamma", "score": 30},
        ]
        full_df = pd.DataFrame(full_data)
        tv = TableView(meta)
        tw = tv.render(full_data)

        row = build_search_widget(
            meta, ViewSpec(), tw, full_df_fn=lambda: full_df.copy()
        )
        search_input = row.objects[0]  # first widget is TextInput

        # Trigger a search
        search_input.value = "alpha"
        # After filtering, only the "Alpha" row should remain
        assert len(tw.value) == 1
        assert tw.value.iloc[0]["title"] == "Alpha"


# ---------------------------------------------------------------------------
# Server-side REST field filtering
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_list_filter_by_string_field(app_with_products):
    """GET /api/ui/product?category=hardware returns only hardware products."""
    async with AsyncClient(
        transport=ASGITransport(app=app_with_products), base_url="http://test"
    ) as client:
        resp = await client.get("/api/ui/product?category=hardware")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert all(r["category"] == "hardware" for r in data)
    assert len(data) == 2


@pytest.mark.asyncio
async def test_list_filter_by_bool_field(app_with_products):
    """GET /api/ui/product?in_stock=true returns only in-stock products."""
    async with AsyncClient(
        transport=ASGITransport(app=app_with_products), base_url="http://test"
    ) as client:
        resp = await client.get("/api/ui/product?in_stock=true")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert all(r["in_stock"] is True for r in data)
    assert len(data) == 2


@pytest.mark.asyncio
async def test_list_filter_unknown_field_ignored(app_with_products):
    """Unknown filter field is silently ignored and full list is returned."""
    async with AsyncClient(
        transport=ASGITransport(app=app_with_products), base_url="http://test"
    ) as client:
        resp = await client.get("/api/ui/product?nonexistent_field=blah")
    assert resp.status_code == 200
    assert resp.json()["total"] == 3


@pytest.mark.asyncio
async def test_list_filter_combined_with_pagination(app_with_products):
    """String filter + pagination work together."""
    async with AsyncClient(
        transport=ASGITransport(app=app_with_products), base_url="http://test"
    ) as client:
        resp = await client.get("/api/ui/product?category=hardware&page=1&page_size=1")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 2
    assert len(body["data"]) == 1


@pytest.mark.asyncio
async def test_list_filter_substring_match(app_with_products):
    """String filter uses LIKE substring matching (case-insensitive)."""
    async with AsyncClient(
        transport=ASGITransport(app=app_with_products), base_url="http://test"
    ) as client:
        resp = await client.get("/api/ui/product?name=Widget")
    assert resp.status_code == 200
    data = resp.json()["data"]
    # "Widget A" and "Widget B" both match
    assert len(data) == 2
    assert all("Widget" in r["name"] for r in data)
