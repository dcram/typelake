"""Turns a t-string into SQL, and records which tables it reads."""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from string.templatelib import Interpolation, Template
from typing import Any

import sqlglot
from sqlglot import exp

from typelake.errors import SqlError
from typelake.model import BaseTable, ColumnRef, quote


@dataclass(frozen=True)
class Rendered:
    sql: str
    dependencies: frozenset[type[BaseTable]]


def render(template: Template) -> Rendered:
    if not isinstance(template, Template):
        raise SqlError('Expected a t-string, e.g. t"SELECT * FROM {Orders}" (note the t)')
    dependencies: set[type[BaseTable]] = set()
    sql = ""
    for text, is_value in _pieces(template, dependencies):
        if is_value and _inside_quotes_or_comment(sql):
            raise SqlError(
                f"A {{...}} cannot be placed inside quotes or comments; "
                f"values are quoted automatically. Near: {sql[-40:]!r}"
            )
        sql += text
    sql = sql.strip().removesuffix(";").rstrip()
    _check(sql, dependencies)
    return Rendered(sql, frozenset(dependencies))


def _pieces(template: Template, dependencies: set[type[BaseTable]]) -> Iterator[tuple[str, bool]]:
    for part in template:
        if isinstance(part, str):
            yield part, False
            continue
        assert isinstance(part, Interpolation)
        if part.conversion or part.format_spec:
            raise SqlError(f"{{{part.expression}}}: format options (!r, :...) are not supported")
        value = part.value
        if isinstance(value, Template):
            yield "", True  # a nested query cannot start inside quotes either
            yield from _pieces(value, dependencies)
        elif isinstance(value, type) and issubclass(value, BaseTable):
            dependencies.add(value)
            yield value.qualified_name(), True
        elif isinstance(value, ColumnRef):
            yield quote(value.name), True
        else:
            try:
                yield literal(value), True
            except SqlError as error:
                raise SqlError(f"{{{part.expression}}}: {error}") from None


def literal(value: Any) -> str:
    """Writes a Python value as a Trino literal."""
    match value:
        case None:
            return "NULL"
        case bool():
            return "true" if value else "false"
        case int():
            return str(value)
        case float() if math.isfinite(value):
            return f"DOUBLE '{value!r}'"
        case Decimal() if value.is_finite():
            return f"DECIMAL '{value:f}'"
        case str():
            return "'" + value.replace("'", "''") + "'"
        case datetime() if value.tzinfo is None:
            return f"TIMESTAMP '{value.isoformat(sep=' ', timespec='microseconds')}'"
        case datetime():
            raise SqlError("datetimes with a time zone are not supported; convert to naive UTC")
        case date():
            return f"DATE '{value.isoformat()}'"
        case list() | tuple() if value:
            return "(" + ", ".join(map(literal, value)) + ")"
        case list() | tuple():
            raise SqlError("an empty list cannot be written in SQL")
    raise SqlError(f"cannot write a {type(value).__name__} in SQL")


def _inside_quotes_or_comment(sql: str) -> bool:
    """Tells whether the end of `sql` is within '...', "...", -- or /* */."""
    closers = {"'": "'", '"': '"', "--": "\n", "/*": "*/"}
    position = 0
    while position < len(sql):
        opener = next((o for o in closers if sql.startswith(o, position)), None)
        if opener is None:
            position += 1
            continue
        end = sql.find(closers[opener], position + len(opener))
        if end == -1:
            return True
        position = end + len(closers[opener])
    return False


def _check(sql: str, dependencies: set[type[BaseTable]]) -> None:
    """Refuses anything but one query, and tables typelake would not see."""
    try:
        statements = sqlglot.parse(sql, dialect="trino")
    except sqlglot.errors.SqlglotError as error:
        raise SqlError(f"Cannot parse the query: {error}") from None
    if len(statements) != 1 or not isinstance(statements[0], exp.Query):
        raise SqlError("A transform must be exactly one SELECT query")
    query = statements[0]
    known = {d.display_name() for d in dependencies}
    ctes = {cte.alias.lower() for cte in query.find_all(exp.CTE)}
    for table in query.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            continue  # a table function
        name = ".".join(p.name.lower() for p in table.parts)
        if name not in known and name not in ctes:
            raise SqlError(
                f"Table {name} is written directly in the SQL, so typelake cannot order the runs. "
                "Declare it as a Source or Table and write {ItsClass}"
            )
