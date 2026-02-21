"""
bridge.py — SQLModel introspection → ModelMeta

Walks a SQLModel class's field definitions and produces a normalized
ModelMeta + FieldMeta representation used by all views, routers, and
the sync engine. No Panel or FastAPI dependencies here.
"""
from __future__ import annotations

import types
from dataclasses import dataclass, field
from typing import Any, Union, get_args, get_origin

try:
    from pydantic_core import PydanticUndefinedType as _PydanticUndefinedType
except ImportError:  # pragma: no cover
    _PydanticUndefinedType = type(None)  # safe fallback


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class FieldMeta:
    """Normalized metadata for a single model field."""
    name: str
    python_type: type
    nullable: bool
    default: Any
    primary_key: bool
    foreign_key: str | None       # e.g. "server.id"
    description: str | None
    index: bool = False
    unique: bool = False

    @property
    def is_relation(self) -> bool:
        return self.foreign_key is not None


@dataclass
class ModelMeta:
    """Normalized metadata for a SQLModel class."""
    model_class: type
    model_name: str               # lower-cased class name, used in URLs
    table_name: str               # actual DB table name
    fields: list[FieldMeta]
    primary_key_field: str | None

    @property
    def data_fields(self) -> list[FieldMeta]:
        """Fields that should appear in views (excludes relationship proxies)."""
        return [f for f in self.fields if not _is_relationship_field(self.model_class, f.name)]

    def get_field(self, name: str) -> FieldMeta | None:
        return next((f for f in self.fields if f.name == name), None)


# ---------------------------------------------------------------------------
# Introspection helpers
# ---------------------------------------------------------------------------

def _unwrap_optional(annotation: Any) -> tuple[type, bool]:
    """
    Resolve ``Optional[X]`` / ``X | None`` → ``(X, True)``.
    Returns ``(annotation, False)`` if not Optional.
    """
    # Python 3.10+ union: int | None
    if isinstance(annotation, types.UnionType):
        args = get_args(annotation)
        non_none = [a for a in args if a is not type(None)]
        is_nullable = type(None) in args
        return (non_none[0] if non_none else annotation, is_nullable)

    # typing.Optional[X] == typing.Union[X, None]
    origin = get_origin(annotation)
    if origin is Union:
        args = get_args(annotation)
        non_none = [a for a in args if a is not type(None)]
        is_nullable = type(None) in args
        return (non_none[0] if non_none else annotation, is_nullable)

    return annotation, False


def _is_relationship_field(model_class: type, field_name: str) -> bool:
    """
    Return True if *field_name* is a SQLModel ``Relationship()`` (not a column).
    These are stored in ``__sqlmodel_relationships__``.
    """
    rels = getattr(model_class, "__sqlmodel_relationships__", {})
    return field_name in rels


def _extract_sqlmodel_field_extras(field_info: Any) -> dict:
    """
    Pull SQLModel-specific extras (primary_key, foreign_key, index, unique)
    from a Pydantic/SQLModel FieldInfo object.

    SQLModel stores these in ``field_info.json_schema_extra`` (a dict) or
    directly on the FieldInfo subclass when using ``sqlmodel.Field()``.
    """
    extras = {
        "primary_key": False,
        "foreign_key": None,
        "index": False,
        "unique": False,
    }

    # Direct attributes (SQLModel's own FieldInfo subclass)
    for attr in extras:
        if hasattr(field_info, attr):
            val = getattr(field_info, attr)
            if val is not None and val is not False and not isinstance(val, _PydanticUndefinedType):
                extras[attr] = val

    # Fallback: json_schema_extra dict
    jse = getattr(field_info, "json_schema_extra", None)
    if isinstance(jse, dict):
        for attr in extras:
            if attr in jse and jse[attr]:
                extras[attr] = jse[attr]

    return extras


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def build_model_meta(model_class: type) -> ModelMeta:
    """
    Introspect *model_class* (a SQLModel subclass) and return a :class:`ModelMeta`.

    Raises ``ValueError`` with a helpful message if the class isn't a proper
    SQLModel table model.
    """
    if not hasattr(model_class, "model_fields"):
        raise ValueError(
            f"'{model_class.__name__}' does not appear to be a SQLModel/Pydantic model. "
            "Make sure it inherits from SQLModel."
        )

    relationship_names = set(getattr(model_class, "__sqlmodel_relationships__", {}).keys())

    fields: list[FieldMeta] = []
    primary_key_field: str | None = None

    for name, field_info in model_class.model_fields.items():
        # Skip relationship back-references — they're not columns
        if name in relationship_names:
            continue

        annotation = field_info.annotation
        python_type, nullable = _unwrap_optional(annotation)

        extras = _extract_sqlmodel_field_extras(field_info)

        if extras["primary_key"]:
            primary_key_field = name
            nullable = True  # PKs are typically Optional[int] = None before insert

        fm = FieldMeta(
            name=name,
            python_type=python_type,
            nullable=nullable,
            default=field_info.default,
            primary_key=extras["primary_key"],
            foreign_key=extras["foreign_key"] or None,
            description=field_info.description,
            index=bool(extras["index"]),
            unique=bool(extras["unique"]),
        )
        fields.append(fm)

    if primary_key_field is None:
        raise ValueError(
            f"Model '{model_class.__name__}' has no primary key field. "
            "Add 'id: int | None = Field(default=None, primary_key=True)' to your model."
        )

    # Determine table name: SQLModel stores it on __tablename__
    table_name = getattr(model_class, "__tablename__", model_class.__name__.lower())
    model_name = model_class.__name__.lower()

    return ModelMeta(
        model_class=model_class,
        model_name=model_name,
        table_name=table_name,
        fields=fields,
        primary_key_field=primary_key_field,
    )
