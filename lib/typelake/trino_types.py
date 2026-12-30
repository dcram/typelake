"""Translates columns into Trino types."""

from datetime import date, datetime
from decimal import Decimal

from typelake.schema import Column

_TYPES: dict[type, str] = {
    bool: "boolean",
    int: "bigint",
    float: "double",
    str: "varchar",
    date: "date",
    datetime: "timestamp(6)",
}


def trino_type(column: Column) -> str:
    if column.python_type is Decimal:
        assert column.precision is not None  # guaranteed by columns_of
        return f"decimal({column.precision.precision},{column.precision.scale})"
    return _TYPES[column.python_type]
