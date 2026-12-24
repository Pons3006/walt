"""Compile sample contracts, run them, and check each answer against its expected rows.

Usage: python scripts/demo.py [contract.json ...] [--engine E] [--dialect D]
  contract.json  the contracts to run; by default every one under tests/contracts
  --engine       the database that runs the SQL: duckdb (the default), postgres, or none
                 to print the SQL only. postgres connects with WALT_PG_DSN.
  --dialect      the SQL wording, such as ansi or postgres@9.4; by default the engine's name
"""

import argparse
import json
import sys
import textwrap
from decimal import Decimal
from pathlib import Path

from contract_sql import generate_sql, testing

TESTS = Path(__file__).resolve().parent.parent / "tests"
sys.path.insert(0, str(TESTS))
from engines import ENGINES  # noqa: E402  (tests/engines.py, shared with the tests)

WIDTH = 60


def sibling(path, suffix):
    other = path.with_name(path.stem + suffix)
    return other.read_text() if other.is_file() else None


def cell(v):
    if v is None:
        return "NULL"
    return f"{float(v):.1f}" if isinstance(v, (float, Decimal)) else str(v)


def table(columns, rows):
    cells = [list(columns)] + [[cell(v) for v in row] for row in rows]
    widths = [max(len(row[i]) for row in cells) for i in range(len(columns))]
    return "\n".join("  " + "  ".join(v.rjust(w) for v, w in zip(row, widths)) for row in cells)


def show(path, model, dialect, engine):
    """Print one contract. True or False when its answer was checked, None otherwise."""
    label = f"{path.parent.name}/{path.stem}"
    question = (sibling(path, ".question.txt") or "(no question written for this contract)").strip()
    print("=" * WIDTH)
    print(f" {label}" + dialect.rjust(WIDTH - len(label) - 1))
    print("=" * WIDTH)
    print("Question")
    print(textwrap.fill(question, WIDTH, initial_indent="  ", subsequent_indent="  "))
    sql = generate_sql(model, json.loads(path.read_text()), dialect)
    print(f"\nSQL\n{'-' * WIDTH}\n{sql};\n")
    if engine is None:
        print("Not run: --engine none.\n\n")
        return None
    columns, rows = engine.query(sql)
    print(f"Answer, run on {engine.name}\n{'-' * WIDTH}\n{table(columns, rows)}\n")
    expected = sibling(path, testing.ROWS)
    if expected is None:
        print("No expected answer to check against.\n\n")
        return None
    expected = json.loads(expected)
    if list(columns) == expected["columns"] and testing.same_rows([tuple(r) for r in rows], expected["rows"]):
        print("Matches the expected answer.\n\n")
        return True
    print(f"Does not match. Expected:\n{table(expected['columns'], expected['rows'])}\n\n")
    return False


def main():
    parser = argparse.ArgumentParser(description="Compile, run and check sample contracts.")
    parser.add_argument("contracts", nargs="*", type=Path)
    parser.add_argument("--engine", choices=[*ENGINES, "none"], default="duckdb")
    parser.add_argument("--dialect")
    args = parser.parse_args()
    dialect = args.dialect or (args.engine if args.engine != "none" else "duckdb")

    paths = args.contracts or sorted((p for p in (TESTS / "contracts").rglob("*.json")
                                      if not p.name.endswith(testing.ROWS)), key=lambda p: (p.stem, p))
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        sys.exit(f"No such contract file: {', '.join(missing)}")
    model = json.loads((TESTS / "fixtures" / "semantic_model.json").read_text())

    try:
        engine = None if args.engine == "none" else ENGINES[args.engine]()
    except Exception as e:
        sys.exit(f"Could not start {args.engine}: {type(e).__name__}: {str(e).strip().splitlines()[0]}")
    try:
        results = [show(p, model, dialect, engine) for p in paths]
    finally:
        if engine:
            engine.close()

    checked = [r for r in results if r is not None]
    if checked:
        print(f"{sum(checked)} of {len(checked)} answers match the expected answers.")
    sys.exit(0 if all(checked) else 1)


if __name__ == "__main__":
    main()
