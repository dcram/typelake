"""Runs against the local cluster: `typelake up`, then `pytest -m integration`."""

import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import pytest
from typelake import Merge, Precision, Source, Table, runner, transform
from typelake.cli import main
from typelake.client import Client
from typelake.project import Project

pytestmark = pytest.mark.integration
EXAMPLE = str(Path(__file__).parents[2] / "examples" / "tpch" / "tables.py")


class Nation(Source, catalog="tpch", schema="tiny"):
    nationkey: int
    name: str
    regionkey: int


@pytest.fixture(scope="session")
def client():
    return Client()


@pytest.fixture
def schema(client):
    name = f"it_{uuid.uuid4().hex[:8]}"
    yield name
    client.execute(f"DROP SCHEMA IF EXISTS lake.{name} CASCADE")


def execute(client, *transforms, only=None):
    project = Project(transforms)
    lines = []
    ok = runner.run(client, project, project.ordered({}, only), lines.append)
    return ok, "\n".join(lines)


def rows(client, table):
    return sorted(client.execute(f"SELECT * FROM {table.qualified_name()}"))


def keyed(schema, query, strategy=None):
    class Keyed(Table, schema=schema, name="keyed"):
        k: int
        v: str | None

    @transform(Keyed, strategy=strategy)
    def fill():
        return query

    return Keyed, fill


@pytest.mark.parametrize("strategy", [None, Merge(key="nationkey")])
def test_running_twice_gives_the_same_rows(client, schema, strategy):
    class Copy(Table, schema=schema, partitioning=["bucket(nationkey, 2)"]):
        nationkey: int
        share: Annotated[Decimal | None, Precision(9, 3)]
        day: date

    @transform(Copy, strategy=strategy)
    def copy():
        return (
            t"SELECT nationkey, nationkey / 7e0 AS share, {date(2024, 1, 2)} AS day FROM {Nation}"
        )

    assert execute(client, copy) == (True, f"lake.{schema}.copy: 25 rows written")
    first = rows(client, Copy)
    assert first[1] == [1, Decimal("0.143"), date(2024, 1, 2)]
    assert execute(client, copy)[0]
    assert rows(client, Copy) == first


def test_merge_updates_and_inserts(client, schema):
    key = Merge(key="k")
    table, one = keyed(schema, t"SELECT * FROM (VALUES (1, 'a'), (2, 'b')) AS x(k, v)", key)
    _, two = keyed(schema, t"SELECT * FROM (VALUES (2, 'B'), (3, 'c')) AS x(k, v)", key)
    assert execute(client, one)[0] and execute(client, two)[0]
    assert rows(client, table) == [[1, "a"], [2, "B"], [3, "c"]]


@pytest.mark.parametrize(
    ("strategy", "bad", "message"),
    [
        (None, t"SELECT CAST(NULL AS bigint) AS k, 'x' AS v", "Keyed.k is null"),
        (Merge(key="k"), t"SELECT CAST(NULL AS bigint) AS k, 'x' AS v", "Keyed.k is null"),
        (Merge(key="k"), t"SELECT * FROM (VALUES (7, 'x'), (7, 'y')) AS x(k, v)", "several rows"),
    ],
)
def test_forbidden_rows_write_nothing(client, schema, strategy, bad, message):
    table, good = keyed(schema, t"SELECT 1 AS k, 'a' AS v", strategy)
    assert execute(client, good)[0]
    ok, log = execute(client, keyed(schema, bad, strategy)[1])
    assert not ok and message in log
    assert rows(client, table) == [[1, "a"]]


@pytest.mark.parametrize("strategy", [None, Merge(key="k")])
def test_schema_changes(client, schema, strategy):
    table, fill = keyed(schema, t"SELECT 1 AS k, 'a' AS v", strategy)
    assert execute(client, fill)[0]

    class Wider(Table, schema=schema, name="keyed"):
        k: int
        v: str | None
        extra: float | None

    @transform(Wider, strategy=strategy)
    def wider():
        return t"SELECT 1 AS k, 'a' AS v, 2.5e0 AS extra"

    assert execute(client, wider)[0]
    assert rows(client, Wider) == [[1, "a", 2.5]]

    ok, log = execute(client, fill)  # the model no longer has `extra`
    assert not ok and 'DROP COLUMN "extra"' in log
    assert rows(client, Wider) == [[1, "a", 2.5]]


def test_type_change_is_refused(client, schema):
    _, fill = keyed(schema, t"SELECT 1 AS k, 'a' AS v")
    assert execute(client, fill)[0]

    class Changed(Table, schema=schema, name="keyed"):
        k: str
        v: str | None

    lines = []
    assert not runner.apply(client, Project([], [Changed]), lines.append)
    assert "is bigint in the table but varchar in the model" in lines[0]


def test_failure_skips_children_only(client, schema):
    class Broken(Table, schema=schema):
        k: int

    class Child(Table, schema=schema):
        k: int

    class Alone(Table, schema=schema):
        k: int

    @transform(Broken)
    def broken():
        return t"SELECT 1 / 0 AS k"

    @transform(Child)
    def child():
        return t"SELECT k FROM {Broken}"

    @transform(Alone)
    def alone():
        return t"SELECT 1 AS k"

    ok, log = execute(client, child, broken, alone)
    assert not ok
    assert "broken: FAILED\n  Division by zero" in log
    assert "child: skipped, because Broken failed" in log
    assert "alone: 1 rows written" in log


def test_output_columns_are_checked(client, schema):
    ok, log = execute(client, keyed(schema, t"SELECT 1 AS k, 'a' AS w")[1])
    assert not ok and "missing v; unexpected w" in log


def test_a_transform_can_read_its_own_table(client, schema):
    class Counter(Table, schema=schema):
        n: int

    @transform(Counter)
    def count():
        return t"SELECT count(*) + 1 AS n FROM {Counter}"

    assert execute(client, count)[0] and execute(client, count)[0]
    assert rows(client, Counter) == [[2]]


def test_work_is_spread_over_all_workers(client):
    cursor = client._connection.cursor()
    cursor.execute(
        "SELECT count(*) FROM tpch.tiny.lineitem l JOIN tpch.tiny.orders o USING (orderkey)"
    ).fetchall()
    used = client.execute(
        "SELECT count(DISTINCT node_id) FROM system.runtime.tasks t "
        "JOIN system.runtime.nodes n USING (node_id) "
        f"WHERE query_id = '{cursor.query_id}' AND NOT coordinator"
    )[0][0]
    assert used == client.worker_count()


def test_example_through_the_cli(capsys):
    assert main(["plan", "--file", EXAMPLE]) == 0
    assert main(["run", "--file", EXAMPLE, "--var", "since=1998-08-01"]) == 0
    assert main(["show", "DailyRevenue", "--file", EXAMPLE, "--limit", "2"]) == 0
    out = capsys.readouterr().out
    assert "MERGE INTO" in out
    assert "rows written" in out
    assert "day         revenue" in out
