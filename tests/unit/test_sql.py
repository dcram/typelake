from datetime import date, datetime
from decimal import Decimal

import pytest

from typelake import Source, Table
from typelake.errors import SqlError
from typelake.sql import literal, render


class Orders(Source, catalog="tpch", schema="tiny"):
    orderkey: int
    orderdate: date


class Customers(Table, schema="raw"):
    custkey: int


@pytest.mark.parametrize(
    ("value", "sql"),
    [
        (None, "NULL"),
        (True, "true"),
        (3, "3"),
        (-3, "-3"),
        (1.5, "DOUBLE '1.5'"),
        (Decimal("1.50"), "DECIMAL '1.50'"),
        ("it's", "'it''s'"),
        (date(2024, 1, 2), "DATE '2024-01-02'"),
        (datetime(2024, 1, 2, 3, 4, 5), "TIMESTAMP '2024-01-02 03:04:05.000000'"),
        ([1, 2], "(1, 2)"),
        (("a", "b"), "('a', 'b')"),
    ],
)
def test_literals(value, sql):
    assert literal(value) == sql


@pytest.mark.parametrize("bad", [[], object(), b"x", {"a": 1}, print])
def test_unsupported_literals(bad):
    with pytest.raises(SqlError):
        literal(bad)


def test_tables_columns_values_and_nesting():
    since = date(1995, 1, 1)
    recent = t"SELECT * FROM {Orders} WHERE {Orders.orderdate} >= {since}"
    got = render(t"SELECT 1 AS one FROM ({recent}) CROSS JOIN {Customers}")
    assert got.sql == (
        'SELECT 1 AS one FROM (SELECT * FROM "tpch"."tiny"."orders" '
        "WHERE \"orderdate\" >= DATE '1995-01-01') CROSS JOIN \"lake\".\"raw\".\"customers\""
    )
    assert got.dependencies == {Orders, Customers}


def test_column_typo_fails_in_python():
    with pytest.raises(AttributeError, match="orderdat"):
        _ = Orders.orderdat


@pytest.mark.parametrize(
    "make",
    [
        lambda v: t"SELECT '{v}'",
        lambda v: t'SELECT "{v}"',
        lambda v: t"SELECT 1 -- {v}\n",
        lambda v: t"SELECT 1 /* {v} */",
    ],
)
def test_no_value_inside_quotes_or_comments(make):
    with pytest.raises(SqlError, match="quotes or comments"):
        render(make("' OR 1=1 --"))


def test_quotes_before_a_value_are_fine():
    v = 1
    assert render(t"SELECT 'it''s', \"a\", {v} /* ok */").sql.endswith("1 /* ok */")


def test_format_specs_are_refused():
    v = 1
    with pytest.raises(SqlError, match="format"):
        render(t"SELECT {v:>3}")


def test_hard_coded_table_is_refused():
    with pytest.raises(SqlError, match=r"tpch\.tiny\.lineitem"):
        render(t"SELECT * FROM {Orders}, tpch.tiny.lineitem")


def test_cte_names_are_not_tables():
    assert render(t"WITH x AS (SELECT * FROM {Orders}) SELECT * FROM x").dependencies == {Orders}


def test_unnest_is_not_a_table():
    assert not render(t"SELECT n FROM UNNEST(sequence(1, 3)) AS u(n)").dependencies


@pytest.mark.parametrize("sql", [t"DROP TABLE x", t"SELECT 1; SELECT 2", t"SELEC 1 FRM", t""])
def test_only_one_valid_query(sql):
    with pytest.raises(SqlError):
        render(sql)


def test_final_semicolon_is_removed():
    assert render(t"SELECT 1 ;\n").sql == "SELECT 1"


def test_plain_strings_are_refused():
    with pytest.raises(SqlError, match="t-string"):
        render("SELECT 1")
