"""Every statement typelake sends to Trino to change something."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from typelake.model import Table, quote
from typelake.schema import Column, columns_of
from typelake.sql import literal
from typelake.transform import Merge, Transform
from typelake.trino_types import trino_type


def create_schema(table: type[Table]) -> str:
    return f"CREATE SCHEMA IF NOT EXISTS {quote(table.table_catalog)}.{quote(table.table_schema)}"


def create_table(table: type[Table]) -> str:
    columns = ",\n".join(
        f"  {quote(c.name)} {trino_type(c)}{'' if c.nullable else ' NOT NULL'}"
        for c in columns_of(table)
    )
    return f"CREATE TABLE {table.qualified_name()} (\n{columns}\n){_with(table)}"


def add_column(table: type[Table], column: Column) -> str:
    return (
        f"ALTER TABLE {table.qualified_name()} ADD COLUMN {quote(column.name)} {trino_type(column)}"
    )


def write(transform: Transform, sql: str) -> str:
    target = transform.target
    names = [quote(c.name) for c in columns_of(target)]
    if not isinstance(transform.strategy, Merge):
        return (
            f"CREATE OR REPLACE TABLE {target.qualified_name()}{_with(target)} AS\n"
            f"{_checked(transform, sql)}"
        )
    keys = [quote(k) for k in transform.strategy.key]
    match = " AND ".join(f"t.{k} = s.{k}" for k in keys)
    updates = ", ".join(f"{n} = s.{n}" for n in names if n not in keys)
    return (
        f"MERGE INTO {target.qualified_name()} AS t\n"
        f"USING (\n{_checked(transform, sql)}\n) AS s\n"
        f"ON {match}\n"
        + (f"WHEN MATCHED THEN UPDATE SET {updates}\n" if updates else "")
        + f"WHEN NOT MATCHED THEN INSERT ({', '.join(names)}) "
        f"VALUES ({', '.join(f's.{n}' for n in names)})"
    )


def _checked(transform: Transform, sql: str) -> str:
    """Casts the query to the model, and makes it fail on rows the model forbids.

    Iceberg only publishes a write once it is complete, so a failure here
    leaves the table as it was.
    """
    target = transform.target
    columns = columns_of(target)
    checks = [
        f"WHEN {quote(c.name)} IS NULL THEN "
        + _fail(f"{target.__name__}.{c.name} is null, but the model does not allow it")
        for c in columns
        if not c.nullable
    ]
    source = f"(\n{sql}\n)"
    if isinstance(transform.strategy, Merge):
        keys = ", ".join(quote(k) for k in transform.strategy.key)
        source = f"(SELECT *, count(*) OVER (PARTITION BY {keys}) AS typelake_copies FROM {source})"
        message = f"{target.__name__}: the query returns several rows for one key ({keys})"
        checks.append(f"WHEN typelake_copies > 1 THEN {_fail(message)}")
    selected = ",\n".join(
        f"  CAST({quote(c.name)} AS {trino_type(c)}) AS {quote(c.name)}" for c in columns
    )
    where = f"\nWHERE CASE\n  {'\n  '.join(checks)}\n  ELSE true END" if checks else ""
    return f"SELECT\n{selected}\nFROM {source}{where}"


def _fail(message: str) -> str:
    return f"CAST(fail({literal(message)}) AS boolean)"


def _with(table: type[Table]) -> str:
    if not table.table_partitioning:
        return ""
    return f"\nWITH (partitioning = ARRAY[{', '.join(map(literal, table.table_partitioning))}])"


@dataclass(frozen=True)
class Diff:
    """What changed in the model since the table was created."""

    added: tuple[Column, ...] = ()
    removed: tuple[str, ...] = ()
    changed: tuple[tuple[Column, str], ...] = ()


def diff(table: type[Table], existing: Mapping[str, str]) -> Diff:
    """Compares the model with the `{column: type}` of the real table."""
    columns = {c.name.lower(): c for c in columns_of(table)}
    return Diff(
        added=tuple(c for name, c in columns.items() if name not in existing),
        removed=tuple(name for name in existing if name not in columns),
        changed=tuple(
            (c, existing[name])
            for name, c in columns.items()
            if name in existing and existing[name] != trino_type(c)
        ),
    )
