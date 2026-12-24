"""Shared test helpers: example files and the test compiler. The databases are in engines.py."""

import json
import os
from pathlib import Path

from contract_sql import Compiler, Registry, testing
from contract_sql.dialects import DUCKDB, FILTER_CLAUSE, GROUPING_SETS, POSTGRES
from engines import DATA_SQL, ENGINES, DuckDB, Postgres  # noqa: F401  (re-exported for the tests)

TESTS = Path(__file__).parent
FIXTURES = TESTS / "fixtures"
MODEL = json.loads((FIXTURES / "semantic_model.json").read_text())
# Sample contracts with expected rows, one folder per extension. The brief's are A, B and C.
CASES = testing.load_cases(TESTS / "contracts")
CASE = {c.name: c for c in CASES}
STANDARD = Registry.standard()

# Each engine runs several dialects, and every one must give the same rows:
#   its own dialect, with every capability;
#   the same with FILTER and GROUPING SETS removed, so those plain forms run;
#   ansi, which has no capabilities, so every plain form runs, null ordering included;
#   on DuckDB, a dialect that upper-cases names, as Snowflake does (DuckDB matches
#   names without regard to case, so the same tables answer);
#   on Postgres, version 9.4, which has FILTER but not GROUPING SETS.
PLAIN_DUCKDB = DUCKDB.without(FILTER_CLAUSE, GROUPING_SETS)
PLAIN_POSTGRES = POSTGRES.without(FILTER_CLAUSE, GROUPING_SETS)
UPPER_DUCKDB = DUCKDB.extend("duckdb-upper", semantics={"identifier_case": "upper"})
COMPILER = Compiler(STANDARD.add(dialects=(PLAIN_DUCKDB, PLAIN_POSTGRES, UPPER_DUCKDB)))
TARGETS = [("duckdb", "duckdb"), ("duckdb", PLAIN_DUCKDB.name), ("duckdb", "ansi"), ("duckdb", UPPER_DUCKDB.name)]
if os.environ.get("WALT_PG_DSN"):
    TARGETS += [("postgres", "postgres"), ("postgres", PLAIN_POSTGRES.name), ("postgres", "ansi"),
                ("postgres", "postgres@9.4")]

