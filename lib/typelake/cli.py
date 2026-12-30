"""The `typelake` command."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from typelake import local, runner, scaffold, statements
from typelake.client import Client, Unreachable
from typelake.errors import TypelakeError
from typelake.project import Project


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return int(args.action(args) or 0)
    except TypelakeError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="typelake", description="Typed tables for your data lake")
    commands = parser.add_subparsers(required=True, metavar="command")

    def add(name: str, action: Any, text: str, *, project: bool = True) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=text, description=text)
        command.set_defaults(action=action)
        if project:
            command.add_argument("--file", type=Path, default=Path("tables.py"))
        return command

    def with_vars(command: argparse.ArgumentParser) -> None:
        command.add_argument(
            "--var", action="append", default=[], type=_variable, metavar="NAME=VALUE"
        )

    add("init", _init, "create an example project", project=False).add_argument("folder", type=Path)
    up = add("up", _up, "start the local cluster", project=False)
    up.add_argument("--workers", type=_positive, help="number of Trino workers")
    up.add_argument("--ui", action="store_true", help="also start a SQL editor")
    add("down", _down, "stop the local cluster and keep its data", project=False)

    with_vars(add("plan", _plan, "show what apply and run would do, without doing it"))
    add("apply", _apply, "create missing tables and columns")
    run = add("run", _run, "fill the tables, parents first")
    run.add_argument("table", nargs="?", help="only this table and its parents")
    with_vars(run)
    show = add("show", _show, "print the first rows of a table")
    show.add_argument("table")
    show.add_argument("--limit", type=_positive, default=10)
    with_vars(add("graph", _graph, "show which tables each table reads"))
    return parser


def _variable(text: str) -> tuple[str, str]:
    name, separator, value = text.partition("=")
    if not separator or not name:
        raise argparse.ArgumentTypeError("expected NAME=VALUE")
    return name, value


def _positive(text: str) -> int:
    if not text.isdecimal() or int(text) < 1:
        raise argparse.ArgumentTypeError("expected a number above 0")
    return int(text)


def _init(args: argparse.Namespace) -> None:
    scaffold.init(args.folder)
    print(f"Created {args.folder}. Next:\n  cd {args.folder}\n  uv run typelake up")


def _up(args: argparse.Namespace) -> None:
    print(local.up(args.workers, args.ui))


def _down(args: argparse.Namespace) -> None:
    local.down()


def _plan(args: argparse.Namespace) -> int:
    project = Project.load(args.file)
    steps = project.ordered(dict(args.var))
    client = Client()
    ok = True
    for table in project.managed:
        try:
            change = runner.change_for(client, table, project.transforms.get(table))
        except Unreachable:
            raise
        except TypelakeError as error:
            ok = False
            print(f"-- {table.display_name()}: REFUSED\n  {error}\n")
            continue
        print(f"-- {table.display_name()}: {change.summary}")
        print("".join(f"{s};\n" for s in change.statements))
    for step in steps:
        print(f"-- fill {step.target.display_name()}")
        print(f"{statements.write(step.transform, step.rendered.sql)};\n")
    return 0 if ok else 1


def _apply(args: argparse.Namespace) -> int:
    return 0 if runner.apply(Client(), Project.load(args.file), _log) else 1


def _run(args: argparse.Namespace) -> int:
    project = Project.load(args.file)
    only = project.find(args.table) if args.table else None
    steps = project.ordered(dict(args.var), only)
    return 0 if runner.run(Client(), project, steps, _log) else 1


def _show(args: argparse.Namespace) -> None:
    table = Project.load(args.file).find(args.table)
    names, rows = Client().query(f"SELECT * FROM {table.qualified_name()} LIMIT {args.limit}")
    cells = [names, *([("NULL" if v is None else str(v)) for v in row] for row in rows)]
    widths = [max(map(len, column)) for column in zip(*cells, strict=True)]
    lines = ["  ".join(c.ljust(w) for c, w in zip(row, widths, strict=True)) for row in cells]
    lines.insert(1, "  ".join("-" * w for w in widths))
    print("\n".join(line.rstrip() for line in lines))


def _graph(args: argparse.Namespace) -> None:
    for step in Project.load(args.file).ordered(dict(args.var)):
        sources = sorted(d.display_name() for d in step.rendered.dependencies)
        print(f"{step.target.display_name()} <- {', '.join(sources) or '(no table)'}")


def _log(message: str) -> None:
    print(message, flush=True)


if __name__ == "__main__":
    sys.exit(main())
