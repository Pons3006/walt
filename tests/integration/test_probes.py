"""Every capability a dialect claims is proved by running its probe on the real engine."""

from contract_sql import testing
from contract_sql.dialects import DUCKDB
from helpers import COMPILER


def test_every_claimed_capability_passes_its_probe(db):
    dialect = COMPILER.registry.dialect(db.dialect)
    assert testing.probe(dialect, db.execute) == []


def test_a_false_claim_is_reported():
    import duckdb
    con = duckdb.connect()
    liar = DUCKDB.extend("liar", probes={"grouping_sets": "SELECT * FROM GROUPING SETS"})
    failures = testing.probe(liar, con.execute)
    assert len(failures) == 1 and "liar claims grouping_sets, but the engine refused its probe" in failures[0]
