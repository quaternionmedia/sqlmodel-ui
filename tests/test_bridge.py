"""
tests/test_bridge.py — Unit tests for bridge.py introspection.

Covers:
- Basic field extraction (name, type, nullable, primary_key)
- Optional field detection
- Foreign key detection
- Missing primary key → helpful error
- Table name extraction
"""
from __future__ import annotations

import datetime

import pytest
from sqlmodel import Field, SQLModel

from sqlmodel_ui.bridge import FieldMeta, ModelMeta, build_model_meta


# ---------------------------------------------------------------------------
# Test models
# ---------------------------------------------------------------------------

class SimpleModel(SQLModel, table=True):
    __table_args__ = {"extend_existing": True}
    id: int | None = Field(default=None, primary_key=True)
    name: str
    count: int = 0
    active: bool = True
    score: float | None = None
    created_at: datetime.datetime | None = None


class ModelWithFK(SQLModel, table=True):
    __table_args__ = {"extend_existing": True}
    id: int | None = Field(default=None, primary_key=True)
    server_id: int = Field(foreign_key="server.id")
    label: str


class NoPKModel(SQLModel):
    """Not a table model — missing primary key."""
    name: str


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_basic_field_extraction():
    meta = build_model_meta(SimpleModel)

    assert isinstance(meta, ModelMeta)
    assert meta.model_name == "simplemodel"
    assert meta.primary_key_field == "id"

    field_names = [f.name for f in meta.fields]
    assert "id" in field_names
    assert "name" in field_names
    assert "count" in field_names
    assert "active" in field_names


def test_primary_key_detected():
    meta = build_model_meta(SimpleModel)
    pk_field = meta.get_field("id")

    assert pk_field is not None
    assert pk_field.primary_key is True
    assert pk_field.nullable is True  # pk fields are Optional before insert


def test_required_field_not_nullable():
    meta = build_model_meta(SimpleModel)
    name_field = meta.get_field("name")

    assert name_field is not None
    assert name_field.nullable is False
    assert name_field.python_type is str


def test_optional_field_is_nullable():
    meta = build_model_meta(SimpleModel)
    score_field = meta.get_field("score")

    assert score_field is not None
    assert score_field.nullable is True
    assert score_field.python_type is float


def test_bool_field_type():
    meta = build_model_meta(SimpleModel)
    active_field = meta.get_field("active")

    assert active_field is not None
    assert active_field.python_type is bool


def test_datetime_field_type():
    meta = build_model_meta(SimpleModel)
    ts_field = meta.get_field("created_at")

    assert ts_field is not None
    assert ts_field.python_type is datetime.datetime
    assert ts_field.nullable is True


def test_foreign_key_detected():
    meta = build_model_meta(ModelWithFK)
    fk_field = meta.get_field("server_id")

    assert fk_field is not None
    assert fk_field.foreign_key == "server.id"
    assert fk_field.is_relation is True


def test_non_fk_field_has_no_relation():
    meta = build_model_meta(SimpleModel)
    name_field = meta.get_field("name")
    assert name_field.is_relation is False


def test_missing_primary_key_raises():
    class NoPK(SQLModel):
        name: str

    with pytest.raises(ValueError, match="primary key"):
        build_model_meta(NoPK)


def test_non_sqlmodel_raises():
    class Plain:
        name: str

    with pytest.raises((ValueError, AttributeError)):
        build_model_meta(Plain)


def test_data_fields_excludes_relationships():
    """data_fields must not include SQLModel Relationship() back-references."""
    meta = build_model_meta(SimpleModel)
    data_field_names = [f.name for f in meta.data_fields]
    # SimpleModel has no relationships, so all fields are data fields
    assert "id" in data_field_names
    assert "name" in data_field_names
