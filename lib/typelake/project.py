"""All the tables and transforms of one Python file, in the order to run them."""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Any

from typelake.errors import ProjectError
from typelake.model import BaseTable, Table
from typelake.sql import Rendered
from typelake.transform import Transform


@dataclass(frozen=True)
class Step:
    transform: Transform
    rendered: Rendered

    @property
    def target(self) -> type[Table]:
        return self.transform.target


class Project:
    def __init__(self, transforms: Iterable[Transform], tables: Iterable[type[BaseTable]] = ()):
        self.transforms: dict[type[BaseTable], Transform] = {}
        for item in transforms:
            if item.target in self.transforms:
                raise ProjectError(f"{item.target.__name__} is filled by two transforms")
            self.transforms[item.target] = item
        self.tables = tuple(dict.fromkeys((*tables, *self.transforms)))
        names: dict[str, type[BaseTable]] = {}
        for table in self.managed:
            other = names.setdefault(table.qualified_name(), table)
            if other is not table:
                raise ProjectError(
                    f"{other.__name__} and {table.__name__} are both {table.display_name()}"
                )

    @classmethod
    def load(cls, path: Path) -> Project:
        if not path.is_file():
            raise ProjectError(f"{path} not found. Use --file, or create a project: typelake init")
        spec = importlib.util.spec_from_file_location(path.stem, path)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        # Lets the file import its neighbours, and Pydantic find its types.
        sys.path.insert(0, str(path.parent.resolve()))
        sys.modules[path.stem] = module
        spec.loader.exec_module(module)
        values = list(vars(module).values())
        return cls(
            [v for v in values if isinstance(v, Transform)],
            [
                v
                for v in values
                if isinstance(v, type) and issubclass(v, BaseTable) and hasattr(v, "table_name")
            ],
        )

    @property
    def managed(self) -> tuple[type[Table], ...]:
        return tuple(t for t in self.tables if issubclass(t, Table))

    def find(self, name: str) -> type[BaseTable]:
        wanted = name.lower()
        for table in self.tables:
            if wanted in (table.__name__.lower(), table.table_name, table.display_name()):
                return table
        known = ", ".join(t.__name__ for t in self.tables)
        raise ProjectError(f"Unknown table {name!r}. Known: {known or 'none'}")

    def ordered(
        self, variables: Mapping[str, Any], only: type[BaseTable] | None = None
    ) -> list[Step]:
        """Steps with parents first. With `only`, that table and its ancestors."""
        declared = {v for t in self.transforms.values() for v in t.variables}
        if unknown := set(variables) - declared:
            raise ProjectError(
                f"Unknown variable {', '.join(sorted(unknown))}. "
                f"Declared: {', '.join(sorted(declared)) or 'none'}"
            )
        if only is not None and only not in self.transforms:
            raise ProjectError(f"{only.__name__} has no transform, so there is nothing to run")

        steps: dict[type[BaseTable], Step] = {}
        graph: dict[type[BaseTable], list[type[BaseTable]]] = {}
        todo = [only] if only is not None else list(self.transforms)
        while todo:
            table = todo.pop()
            if table in steps:
                continue
            step = Step(self.transforms[table], self.transforms[table].render(variables))
            steps[table] = step
            graph[table] = self.parents(step)
            todo.extend(graph[table])
        try:
            return [steps[t] for t in TopologicalSorter(graph).static_order()]
        except CycleError as error:
            path = " -> ".join(t.__name__ for t in error.args[1])
            raise ProjectError(f"These tables depend on each other: {path}") from None

    def parents(self, step: Step) -> list[type[BaseTable]]:
        """Tables to run before this one. A transform may read its own current rows."""
        return sorted(
            (
                d
                for d in step.rendered.dependencies
                if d in self.transforms and d is not step.target
            ),
            key=lambda t: t.display_name(),
        )
