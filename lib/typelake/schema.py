"""Reads the columns of a Pydantic model.

Nothing here knows about Trino. Other targets (PostgreSQL, OpenSearch) can
translate the same columns into their own types.
"""

from __future__ import annotations

import types
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Union, get_args, get_origin

from pydantic import BaseModel

from typelake.errors import ModelError

SUPPORTED: tuple[type, ...] = (bool, int, float, str, date, datetime, Decimal)


@dataclass(frozen=True)
class Precision:
    """Total digits and digits after the point: `Annotated[Decimal, Precision(18, 2)]`."""

    precision: int
    scale: int

    def __post_init__(self) -> None:
        if not (1 <= self.precision <= 38 and 0 <= self.scale <= self.precision):
            raise ModelError(
                f"Invalid {self}: expected 1 <= precision <= 38, 0 <= scale <= precision"
            )


@dataclass(frozen=True)
class Column:
    name: str
    python_type: type
    nullable: bool
    precision: Precision | None = None


def columns_of(model: type[BaseModel]) -> tuple[Column, ...]:
    columns = []
    for name, field in model.model_fields.items():
        where = f"{model.__name__}.{name}"
        python_type, nullable, metadata = _unwrap(field.annotation, where)
        precision = next(
            (m for m in (*field.metadata, *metadata) if isinstance(m, Precision)), None
        )
        if python_type is Decimal and precision is None:
            raise ModelError(
                f"{where}: a Decimal needs a precision, e.g. Annotated[Decimal, Precision(18, 2)]"
            )
        columns.append(Column(name, python_type, nullable, precision))
    return tuple(columns)


def _unwrap(annotation: Any, where: str) -> tuple[type, bool, tuple[Any, ...]]:
    """Strips `Annotated` and `| None` down to one supported type."""
    if get_origin(annotation) is Annotated:
        inner, *metadata = get_args(annotation)
        python_type, nullable, nested = _unwrap(inner, where)
        return python_type, nullable, (*metadata, *nested)
    if get_origin(annotation) in (Union, types.UnionType):
        args = [a for a in get_args(annotation) if a is not type(None)]
        if len(args) == 1:
            python_type, _, metadata_ = _unwrap(args[0], where)
            return python_type, True, metadata_
    if annotation in SUPPORTED:
        return annotation, False, ()
    supported = ", ".join(t.__name__ for t in SUPPORTED)
    raise ModelError(f"{where}: unsupported type {annotation!r}. Supported: {supported}")
