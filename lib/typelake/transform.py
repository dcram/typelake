"""Links a table to the query that fills it."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from inspect import signature
from string.templatelib import Template
from typing import Any

from pydantic import ValidationError, validate_call

from typelake.errors import ProjectError
from typelake.model import Table
from typelake.schema import columns_of
from typelake.sql import Rendered, render


@dataclass(frozen=True)
class Replace:
    """Rebuilds the whole table. Readers see the old rows until the new ones are ready."""


@dataclass(frozen=True, init=False)
class Merge:
    """Updates the rows whose key exists, inserts the others. Never deletes a row."""

    key: tuple[str, ...]

    def __init__(self, key: str | Sequence[str]) -> None:
        object.__setattr__(self, "key", (key,) if isinstance(key, str) else tuple(key))


type Strategy = Replace | Merge


@dataclass(frozen=True)
class Transform:
    target: type[Table]
    strategy: Strategy
    function: Callable[..., Template]

    @property
    def variables(self) -> frozenset[str]:
        return frozenset(signature(self.function).parameters)

    def render(self, variables: Mapping[str, Any]) -> Rendered:
        """Builds the SQL. Variables this transform does not declare are ignored."""
        own = {k: v for k, v in variables.items() if k in self.variables}
        try:
            template = validate_call(self.function)(**own)
        except ValidationError as error:
            details = "; ".join(
                f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()
            )
            raise ProjectError(f"{self.target.__name__}: invalid variable: {details}") from None
        return render(template)


def transform(
    target: type[Table], *, strategy: Strategy | None = None
) -> Callable[[Callable[..., Template]], Transform]:
    if not (isinstance(target, type) and issubclass(target, Table)):
        raise ProjectError(f"@transform needs a Table, got {target!r}")
    strategy = strategy or Replace()
    if isinstance(strategy, Merge):
        _check_key(target, strategy)

    def decorate(function: Callable[..., Template]) -> Transform:
        return Transform(target, strategy, function)

    return decorate


def _check_key(target: type[Table], strategy: Merge) -> None:
    columns = {c.name: c for c in columns_of(target)}
    if not strategy.key:
        raise ProjectError(f"{target.__name__}: Merge needs at least one key column")
    for name in strategy.key:
        if name not in columns:
            raise ProjectError(f"{target.__name__}: merge key {name!r} is not a column")
        if columns[name].nullable:
            raise ProjectError(
                f"{target.__name__}: merge key {name!r} cannot be nullable, "
                "since two NULLs never match and each run would add rows"
            )
