"""The same contract always produces the same bytes."""

import os
from pathlib import Path

import pytest

from helpers import COMPILER

GOLDEN = Path(__file__).parent.parent / "golden"
DIALECTS = sorted(COMPILER.registry.dialects)
CASES = [(name, dialect) for name in "ABC" for dialect in DIALECTS]


def sql(model, contract, dialect):
    return COMPILER.compile(model, contract, dialect).sql


def reverse_keys(value):
    """The same JSON with every object's keys in reverse order."""
    if isinstance(value, dict):
        return {k: reverse_keys(value[k]) for k in reversed(list(value))}
    if isinstance(value, list):
        return [reverse_keys(v) for v in value]
    return value


@pytest.mark.parametrize("name, dialect", CASES)
def test_repeated_calls_are_identical(model, contracts, name, dialect):
    first = sql(model, contracts[name], dialect)
    assert all(sql(model, contracts[name], dialect) == first for _ in range(200))


@pytest.mark.parametrize("name, dialect", CASES)
def test_key_order_does_not_matter(model, contracts, name, dialect):
    expected = sql(model, contracts[name], dialect)
    assert sql(reverse_keys(model), reverse_keys(contracts[name]), dialect) == expected


@pytest.mark.parametrize("name, dialect", CASES)
def test_golden_sql(model, contracts, name, dialect):
    """Run with UPDATE_GOLDEN=1 to rewrite the files after an intended change."""
    path = GOLDEN / f"{name}.{dialect}.sql"
    text = sql(model, contracts[name], dialect) + "\n"
    if os.environ.get("UPDATE_GOLDEN"):
        path.write_text(text)
    assert path.read_text() == text


@pytest.mark.parametrize("name", "ABC")
def test_dialects_differ_only_in_the_text_type(model, contracts, name):
    duckdb = sql(model, contracts[name], "duckdb")
    postgres = sql(model, contracts[name], "postgres")
    assert postgres == duckdb.replace("AS VARCHAR)", "AS TEXT)")


def test_fallback_spellings(model, contracts):
    plain = sql(model, contracts["B"], "duckdb-without-filter_clause-grouping_sets")
    assert "FILTER" not in plain and "GROUPING" not in plain
    assert "SUM(CASE WHEN" in plain and "UNION ALL" in plain
    rich = sql(model, contracts["B"], "duckdb")
    assert "FILTER (WHERE" in rich and "GROUPING SETS" in rich and "UNION" not in rich
