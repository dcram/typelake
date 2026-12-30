from datetime import date
from decimal import Decimal
from typing import Annotated

from typelake import Merge, Precision, Source, Table, transform


# A table that already exists. Trino generates this one on the fly.
class Orders(Source, catalog="tpch", schema="tiny"):
    orderkey: int
    orderdate: date
    totalprice: float


# A table typelake creates for you.
class DailyRevenue(Table, schema="marts", partitioning=["year(day)"]):
    day: date
    revenue: Annotated[Decimal, Precision(18, 2)]
    orders: int


# How to fill it. Change `since`, or pass --var since=1998-01-01.
@transform(DailyRevenue, strategy=Merge(key=["day"]))
def daily_revenue(since: date = date(1992, 1, 1)):
    recent = t"SELECT * FROM {Orders} WHERE {Orders.orderdate} >= {since}"
    return t"""
        SELECT orderdate AS day, sum(totalprice) AS revenue, count(*) AS orders
        FROM ({recent})
        GROUP BY orderdate
    """
