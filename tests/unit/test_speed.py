"""The brief's budget: under 10 ms from contract in to SQL string out. The median is checked,
not the slowest call, so a busy machine does not fail the test at random.
scripts/bench.py gives the full numbers."""

import statistics
import time

import pytest

from contract_sql import generate_sql
from helpers import CASE, MODEL

BUDGET_MS = 10.0


@pytest.mark.parametrize("dialect", ["duckdb", "postgres", "ansi"])
@pytest.mark.parametrize("name", "ABC")
def test_median_call_is_under_budget(name, dialect):
    contract = CASE[name].contract
    generate_sql(MODEL, contract, dialect)  # the first call finds the plug-ins
    times = []
    for _ in range(50):
        start = time.perf_counter()
        generate_sql(MODEL, contract, dialect)
        times.append((time.perf_counter() - start) * 1e3)
    assert statistics.median(times) < BUDGET_MS
