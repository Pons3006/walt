"""Generated contracts: many random valid contracts, compiled for every dialect, must
return the same rows as the reference, DuckDB with every capability. This finds gaps
between strategies that no hand-written test covers."""

import random

import pytest

from contract_sql import testing
from helpers import COMPILER, DuckDB

COUNT = 120
SEED = 20261220
FILTERS = [
    {"field": "region", "op": "in", "value": ["North", "West"]},
    {"field": "channel", "op": "=", "value": "Online"},
    {"field": "fiscal_year", "op": ">=", "value": 2026},
    {"field": "region", "op": "!=", "value": "South"},
]


def generate(rng):
    contract: dict = {"metrics": []}
    for name in rng.sample(["total_revenue", "order_count"], rng.randint(1, 2)):
        metric = {"name": name}
        if rng.random() < 0.4:
            metric["as"] = f"{name}_retail"
            metric["filters"] = [{"field": "channel", "op": "=", "value": "Retail"}]
        contract["metrics"].append(metric)
    dimensions = ["region", "channel", "fiscal_year"]
    if rng.random() < 0.35:
        contract["compare"] = {"dimension": "fiscal_year", "periods": ["2025", "2026"], "primary": "2026"}
        dimensions.remove("fiscal_year")
    contract["group_by"] = rng.sample(dimensions, rng.randint(0, 2))
    if rng.random() < 0.5:
        contract["filters"] = rng.sample(FILTERS, rng.randint(1, 2))
    if contract["group_by"] and rng.random() < 0.5:
        contract["totals"] = "grand"
    return contract


CONTRACTS = [generate(random.Random(SEED + i)) for i in range(COUNT)]


@pytest.fixture(scope="module")
def reference():
    from helpers import MODEL
    con = DuckDB()
    rows = [con.query(COMPILER.compile(MODEL, c, "duckdb").sql) for c in CONTRACTS]
    con.close()
    return rows


def test_generated_contracts_cover_every_strategy(model):
    used = set()
    for dialect in ("duckdb", "ansi", "postgres"):
        for c in CONTRACTS:
            used.update(COMPILER.compile(model, c, dialect).lineage["strategies"])
    # No contract divides one integer by another today (the percent change multiplies by
    # 100.0 first), so as_real is covered by test_division_keeps_the_fraction_on_every_engine.
    assert used | {"division:as_real"} == {f"{s.construct}:{s.name}" for s in COMPILER.registry.strategies}


def test_every_dialect_agrees_with_the_reference(db, model, reference):
    failures = []
    for contract, (columns, rows) in zip(CONTRACTS, reference):
        got_columns, got = db.query(db.compile(model, contract))
        if list(got_columns) != list(columns) or not testing.same_rows([tuple(r) for r in got], rows):
            failures.append(f"{contract}: {got} != {rows}")
    assert not failures, f"{len(failures)} of {COUNT} differ on {db.dialect}:\n" + "\n".join(failures[:3])
