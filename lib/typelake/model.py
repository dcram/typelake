"""Tables as Pydantic models."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, ClassVar

from pydantic import BaseModel
from pydantic._internal._model_construction import ModelMetaclass

from typelake.errors import ModelError


def quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


@dataclass(frozen=True)
class ColumnRef:
    """What `Orders.orderdate` returns: a column name to use in a SQL template."""

    table: str
    name: str


class _TableMeta(ModelMetaclass):
    def __getattr__(cls, name: str) -> Any:
        fields = cls.__dict__.get("__pydantic_fields__", {})
        if name in fields:
            return ColumnRef(cls.__name__, name)
        if name.startswith("_"):
            return super().__getattr__(name)  # type: ignore[misc]
        raise AttributeError(f"{cls.__name__} has no column {name!r}. Columns: {', '.join(fields)}")


class BaseTable(BaseModel, metaclass=_TableMeta):
    table_catalog: ClassVar[str]
    table_schema: ClassVar[str]
    table_name: ClassVar[str]
    table_partitioning: ClassVar[tuple[str, ...]] = ()

    @classmethod
    def _locate(cls, catalog: str | None, schema: str | None, name: str | None) -> None:
        if not catalog:
            raise ModelError(f'{cls.__name__}: missing catalog, e.g. catalog="tpch"')
        if not schema:
            raise ModelError(f'{cls.__name__}: missing schema, e.g. schema="marts"')
        # Trino identifiers are case-insensitive and stored in lower case.
        cls.table_catalog = catalog.lower()
        cls.table_schema = schema.lower()
        cls.table_name = (name or _snake_case(cls.__name__)).lower()

    @classmethod
    def qualified_name(cls) -> str:
        return ".".join(map(quote, (cls.table_catalog, cls.table_schema, cls.table_name)))

    @classmethod
    def display_name(cls) -> str:
        return f"{cls.table_catalog}.{cls.table_schema}.{cls.table_name}"


class Source(BaseTable):
    """A table that already exists. typelake reads it and never changes it."""

    def __init_subclass__(
        cls,
        *,
        catalog: str | None = None,
        schema: str | None = None,
        name: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init_subclass__(**kwargs)
        cls._locate(catalog, schema, name)


class Table(BaseTable):
    """A table created and filled by typelake."""

    def __init_subclass__(
        cls,
        *,
        catalog: str = "lake",
        schema: str | None = None,
        name: str | None = None,
        partitioning: Sequence[str] = (),
        **kwargs: Any,
    ) -> None:
        super().__init_subclass__(**kwargs)
        cls._locate(catalog, schema, name)
        cls.table_partitioning = (
            (partitioning,) if isinstance(partitioning, str) else tuple(partitioning)
        )


def _snake_case(name: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", name).lower()
