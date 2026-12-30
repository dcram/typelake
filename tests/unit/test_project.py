from datetime import date

import pytest
from typelake import Merge, Source, Table, transform
from typelake.errors import ProjectError
from typelake.project import Project


class Raw(Source, catalog="tpch", schema="tiny"):
    k: int


class A(Table, schema="s"):
    k: int


class B(Table, schema="s"):
    k: int
    n: int | None


class C(Table, schema="s"):
    k: int


@transform(A)
def a(since: date = date(1992, 1, 1)):
    return t"SELECT k FROM {Raw} WHERE d > {since}"


@transform(B, strategy=Merge(key="k"))
def b():
    return t"SELECT k, 1 AS n FROM {A}"


@transform(C)
def c():
    return t"SELECT k FROM {A} JOIN {B} USING (k)"


def names(steps):
    return [s.target.__name__ for s in steps]


def test_parents_run_first():
    assert names(Project([c, b, a]).ordered({})) == ["A", "B", "C"]


def test_only_includes_ancestors():
    assert names(Project([c, b, a]).ordered({}, only=B)) == ["A", "B"]


def test_variables_are_coerced():
    assert "DATE '1995-01-01'" in a.render({"since": "1995-01-01"}).sql


def test_invalid_variable():
    with pytest.raises(ProjectError, match="A: invalid variable: since"):
        a.render({"since": "yesterday"})


def test_missing_variable():
    @transform(A)
    def needs(day: date):
        return t"SELECT {day} AS k"

    with pytest.raises(ProjectError, match="day"):
        needs.render({})


def test_unknown_variable():
    with pytest.raises(ProjectError, match="Unknown variable sinc.*since"):
        Project([a]).ordered({"sinc": "1995-01-01"})


def test_cycle():
    @transform(A)
    def from_c():
        return t"SELECT k FROM {C}"

    with pytest.raises(ProjectError, match="depend on each other"):
        Project([from_c, b, c]).ordered({})


def test_reading_its_own_rows_is_not_a_cycle():
    @transform(A)
    def again():
        return t"SELECT k FROM {A} UNION SELECT k FROM {Raw}"

    assert names(Project([again]).ordered({})) == ["A"]


def test_two_transforms_for_one_table():
    @transform(A)
    def other():
        return t"SELECT 1 AS k"

    with pytest.raises(ProjectError, match="two transforms"):
        Project([a, other])


def test_two_models_for_one_table():
    class Twin(Table, schema="s", name="a"):
        k: int

    with pytest.raises(ProjectError, match="both lake.s.a"):
        Project([a], [Twin])


@pytest.mark.parametrize(
    ("key", "message"), [("x", "not a column"), ("n", "nullable"), ([], "at least")]
)
def test_merge_key(key, message):
    with pytest.raises(ProjectError, match=message):
        transform(B, strategy=Merge(key=key))


def test_find():
    project = Project([a], [Raw])
    assert project.find("raw") is project.find("tpch.tiny.raw") is Raw
    with pytest.raises(ProjectError, match="Known: Raw, A"):
        project.find("nope")
