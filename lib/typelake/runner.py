"""Applies models to the catalog and runs transforms."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from typelake import statements
from typelake.client import Client, Unreachable
from typelake.errors import ClusterError, ProjectError, TypelakeError
from typelake.model import BaseTable, Table
from typelake.project import Project, Step
from typelake.schema import columns_of
from typelake.transform import Replace, Transform
from typelake.trino_types import trino_type

type Log = Callable[[str], None]


@dataclass(frozen=True)
class Change:
    """What must happen before a table matches its model."""

    summary: str
    statements: tuple[str, ...] = ()


def change_for(client: Client, table: type[Table], transform: Transform | None) -> Change:
    """Raises if the change would lose data: typelake never does that by itself."""
    existing = client.existing_columns(table)
    if existing is None:
        return Change("create", (statements.create_schema(table), statements.create_table(table)))
    diff = statements.diff(table, existing)
    name = table.qualified_name()
    problems = [
        f"column {column!r} exists in the table but not in the model. To drop it and its data: "
        f'ALTER TABLE {name} DROP COLUMN "{column}"'
        for column in diff.removed
    ]
    problems += [
        f"column {column.name!r} is {actual} in the table but {trino_type(column)} in the model. "
        f'To change it: ALTER TABLE {name} ALTER COLUMN "{column.name}" '
        f"SET DATA TYPE {trino_type(column)}"
        for column, actual in diff.changed
    ]
    rebuilt = transform is not None and isinstance(transform.strategy, Replace)
    problems += [
        f"new column {column.name!r} must be nullable, since existing rows have no value for it"
        for column in diff.added
        if not column.nullable and not rebuilt
    ]
    if problems:
        raise ProjectError(f"{table.__name__}: " + "\n  ".join(problems))
    if not diff.added:
        return Change("up to date")
    return Change(
        "add " + ", ".join(c.name for c in diff.added),
        tuple(statements.add_column(table, c) for c in diff.added),
    )


def apply(client: Client, project: Project, log: Log) -> bool:
    """Creates missing tables and columns. Returns False if a table was refused."""
    ok = True
    for table in project.managed:
        try:
            change = _apply_one(client, table, project)
            log(f"{table.display_name()}: {change.summary}")
        except Unreachable:
            raise
        except TypelakeError as error:
            ok = False
            log(f"{table.display_name()}: FAILED\n  {error}")
    return ok


def _apply_one(client: Client, table: type[Table], project: Project) -> Change:
    change = change_for(client, table, project.transforms.get(table))
    for statement in change.statements:
        client.execute(statement)
    return change


def run(client: Client, project: Project, steps: list[Step], log: Log) -> bool:
    """Runs steps in order. A failure skips the tables below it, not the others."""
    failed: set[type[BaseTable]] = set()
    for step in steps:
        name = step.target.display_name()
        if blocked := [p for p in project.parents(step) if p in failed]:
            failed.add(step.target)
            log(f"{name}: skipped, because {', '.join(p.__name__ for p in blocked)} failed")
            continue
        try:
            rows = _run_one(client, project, step)
            log(f"{name}: {rows} rows written")
        except Unreachable:
            raise
        except TypelakeError as error:
            failed.add(step.target)
            log(f"{name}: FAILED\n  {error}")
    return not failed


def _run_one(client: Client, project: Project, step: Step) -> Any:
    _apply_one(client, step.target, project)
    _check_output(client, step)
    return client.execute(statements.write(step.transform, step.rendered.sql))[0][0]


def _check_output(client: Client, step: Step) -> None:
    expected = {c.name.lower() for c in columns_of(step.target)}
    actual = {name.lower() for name in client.output_columns(step.rendered.sql)}
    details = []
    if missing := expected - actual:
        details.append(f"missing {', '.join(sorted(missing))}")
    if extra := actual - expected:
        details.append(f"unexpected {', '.join(sorted(extra))}")
    if details:
        raise ClusterError(
            f"The query does not return the columns of {step.target.__name__}: {'; '.join(details)}"
        )
