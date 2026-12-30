# typelake

**Describe your data lake tables as Pydantic models. Fill them with SQL. Run it on any host.**

```python
class Orders(Source, catalog="tpch", schema="tiny"):  # a table that exists
    orderkey: int
    orderdate: date
    totalprice: float


class DailyRevenue(Table, schema="marts"):  # a table typelake creates
    day: date
    revenue: Annotated[Decimal, Precision(18, 2)]
    orders: int


@transform(DailyRevenue, strategy=Merge(key=["day"]))  # how to fill it
def daily_revenue(since: date = date(1992, 1, 1)):
    return t"""
        SELECT orderdate AS day, sum(totalprice) AS revenue, count(*) AS orders
        FROM {Orders}
        WHERE {Orders.orderdate} >= {since}
        GROUP BY orderdate
    """
```

From this, typelake creates the table, runs the transforms in the right order and
checks the result against the model. Tables are [Iceberg](https://iceberg.apache.org)
tables queried by [Trino](https://trino.io): open formats, no cloud lock-in.

> Early version: the local cluster and the library work. AWS and Scaleway deployments come next.

## Getting started

You need [Docker](https://docs.docker.com/get-docker) with about 5 GB of free memory, and a
recent [uv](https://docs.astral.sh/uv) (it installs Python 3.15 for you).

```bash
uvx --from git+https://github.com/dcram/typelake typelake init demo
cd demo
uv run typelake up                  # Trino, a catalog and S3 storage, on your machine
uv run typelake run                 # creates and fills the tables
uv run typelake show DailyRevenue
```

```
day         revenue     orders
----------  ----------  ------
1992-12-28  926792.13   6
1992-12-30  1074004.41  8
```

Everything you just ran is in `tables.py`. Change it, then:

```bash
uv run typelake plan                       # the exact SQL, without running it
uv run typelake run --var since=1998-01-01 # override a variable
uv run typelake up --ui                    # browse and query on http://localhost:8978
uv run typelake down                       # stop; your data is kept
```

## What to know

**Variables are function parameters.** Pydantic validates them, and values are always quoted
for you. There is no template language: queries nest, and Python does the rest.

```python
recent = t"SELECT * FROM {Orders} WHERE {Orders.orderdate} >= {since}"
return t"SELECT count(*) AS n FROM ({recent})"
```

**Two ways to write a table**, both safe to run again:

| Strategy | Effect |
|---|---|
| `Replace()` (default) | Rebuilds the table |
| `Merge(key=[...])` | Updates known keys, inserts the others, deletes nothing |

**typelake refuses rather than guesses.** A null in a required column, a duplicate merge key,
a removed column or a changed type stops that table and leaves it as it was.

**Types:** `int`, `float`, `str`, `bool`, `date`, `datetime`, and `Decimal` with a `Precision`.
Write `int | None` for a nullable column.

**Another cluster:** set `TYPELAKE_TRINO_URL`, e.g. `https://user:password@trino.example.com`.

**Not handled yet:** changing the partitioning of an existing `Merge` table, renaming a column.

## Commands

| Command | Effect |
|---|---|
| `init FOLDER` | Create an example project |
| `up [--workers N] [--ui]` / `down` | Start / stop the local cluster |
| `plan` | Show changes and SQL, without running anything |
| `apply` | Create missing tables and columns |
| `run [TABLE]` | Fill all tables, or one table and its parents |
| `show TABLE` | Print the first rows |
| `graph` | Show which tables each table reads |

## Learn the concepts (in French)

1. [Qui fait quoi dans un data lake](docs/concepts/1-architecture.md)
2. [Iceberg et le catalogue](docs/concepts/2-iceberg.md)
3. [Que scaler pour une très grosse requête](docs/concepts/3-scaler.md)

## Contributing

```bash
uv sync
uv run typelake up
uv run pytest                       # add -m "not integration" to skip the cluster
uv run ruff check . && uv run mypy
```

`infra/` holds the clusters, `lib/typelake` the library, `examples/` the project `init` copies.

Licence: [Apache-2.0](LICENSE).
