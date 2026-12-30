import sqlglot
from typelake import Merge, Table, transform
from typelake.schema import Column
from typelake.statements import Diff, add_column, create_schema, create_table, diff, write


class T(Table, schema="s", partitioning=["bucket(k, 4)"]):
    k: int
    label: str | None


@transform(T)
def replace():
    return t"SELECT 1 AS k, 'a' AS label"


@transform(T, strategy=Merge(key=["k"]))
def merge():
    return t"SELECT 1 AS k, 'a' AS label"


def test_ddl():
    assert create_schema(T) == 'CREATE SCHEMA IF NOT EXISTS "lake"."s"'
    assert create_table(T) == (
        'CREATE TABLE "lake"."s"."t" (\n  "k" bigint NOT NULL,\n  "label" varchar\n)\n'
        "WITH (partitioning = ARRAY['bucket(k, 4)'])"
    )
    assert (
        add_column(T, Column("x", int, True)) == 'ALTER TABLE "lake"."s"."t" ADD COLUMN "x" bigint'
    )


CHECKED = """SELECT
  CAST("k" AS bigint) AS "k",
  CAST("label" AS varchar) AS "label"
FROM {source}
WHERE CASE
  WHEN "k" IS NULL THEN CAST(fail('T.k is null, but the model does not allow it') AS boolean)"""


def test_replace():
    assert write(replace, "SELECT 1") == (
        'CREATE OR REPLACE TABLE "lake"."s"."t"\n'
        "WITH (partitioning = ARRAY['bucket(k, 4)']) AS\n"
        + CHECKED.format(source="(\nSELECT 1\n)")
        + "\n  ELSE true END"
    )


def test_merge():
    sql = write(merge, "SELECT 1")
    source = '(SELECT *, count(*) OVER (PARTITION BY "k") AS typelake_copies FROM (\nSELECT 1\n))'
    assert CHECKED.format(source=source) in sql
    assert "WHEN typelake_copies > 1 THEN CAST(fail(" in sql
    assert 'ON t."k" = s."k"' in sql
    assert 'WHEN MATCHED THEN UPDATE SET "label" = s."label"\n' in sql
    assert 'WHEN NOT MATCHED THEN INSERT ("k", "label") VALUES (s."k", s."label")' in sql


def test_merge_with_only_keys_has_no_update():
    class OnlyKey(Table, schema="s"):
        k: int

    @transform(OnlyKey, strategy=Merge(key="k"))
    def fill():
        return t"SELECT 1 AS k"

    assert "WHEN MATCHED" not in write(fill, "SELECT 1")


def test_statements_parse():
    for item in (replace, merge):
        assert len(sqlglot.parse(write(item, "SELECT 1"), dialect="trino")) == 1


def test_diff():
    assert diff(T, {"k": "bigint", "label": "varchar"}) == Diff()
    got = diff(T, {"k": "integer", "old": "varchar"})
    assert [c.name for c in got.added] == ["label"]
    assert got.removed == ("old",)
    assert [(c.name, was) for c, was in got.changed] == [("k", "integer")]
