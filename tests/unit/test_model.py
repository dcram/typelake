from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Optional

import pytest

from typelake import Precision, Source, Table
from typelake.errors import ModelError
from typelake.schema import columns_of
from typelake.trino_types import trino_type


class Everything(Table, schema="s"):
    a: int
    b: str
    c: float
    d: bool
    e: date
    f: datetime
    g: Annotated[Decimal, Precision(18, 2)]
    h: int | None
    i: Optional[Annotated[Decimal, Precision(5, 1)]]  # noqa: UP045
    j: Annotated[Decimal | None, Precision(6, 3)]


def test_types_and_nullability():
    got = {c.name: (trino_type(c), c.nullable) for c in columns_of(Everything)}
    assert got == {
        "a": ("bigint", False),
        "b": ("varchar", False),
        "c": ("double", False),
        "d": ("boolean", False),
        "e": ("date", False),
        "f": ("timestamp(6)", False),
        "g": ("decimal(18,2)", False),
        "h": ("bigint", True),
        "i": ("decimal(5,1)", True),
        "j": ("decimal(6,3)", True),
    }


def test_decimal_needs_a_precision():
    class T(Table, schema="s"):
        x: Decimal

    with pytest.raises(ModelError, match="T.x.*Precision"):
        columns_of(T)


@pytest.mark.parametrize("bad", [bytes, list[int], int | str, dict])
def test_unknown_types_are_refused(bad):
    class T(Table, schema="s"):
        x: bad

    with pytest.raises(ModelError, match="T.x"):
        columns_of(T)


def test_names():
    class DailyRevenue(Table, schema="marts"):
        day: date

    class Orders(Source, catalog="tpch", schema="tiny", name="ORDERS2"):
        k: int

    assert DailyRevenue.qualified_name() == '"lake"."marts"."daily_revenue"'
    assert Orders.qualified_name() == '"tpch"."tiny"."orders2"'


def test_schema_is_required():
    with pytest.raises(ModelError, match="schema"):

        class T(Table):
            x: int


def test_source_needs_a_catalog():
    with pytest.raises(ModelError, match="catalog"):

        class T(Source, schema="s"):
            x: int


def test_models_still_validate_like_pydantic():
    class T(Table, schema="s"):
        x: int

    assert T(x="3").x == 3
