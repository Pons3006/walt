"""Time generate_sql from contract in to SQL string out, per contract and dialect.

Usage: python scripts/bench.py [runs]
"""

import json
import platform
import statistics
import sys
import time
from pathlib import Path

from contract_sql import generate_sql, testing

TESTS = Path(__file__).parent.parent / "tests"


def main():
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    model = json.loads((TESTS / "fixtures" / "semantic_model.json").read_text())
    print(f"{platform.machine()} {platform.system()}, Python {platform.python_version()}, {runs} runs each\n")
    print(f"{'contract':<10}{'dialect':<10}{'median ms':>11}{'p99 ms':>10}{'max ms':>10}")
    brief = {case.name: case.contract for case in testing.load_cases(TESTS / "contracts")}
    for name in "ABC":
        contract = brief[name]
        for dialect in ("duckdb", "postgres"):
            for _ in range(100):  # warm up
                generate_sql(model, contract, dialect)
            times = []
            for _ in range(runs):
                start = time.perf_counter_ns()
                generate_sql(model, contract, dialect)
                times.append((time.perf_counter_ns() - start) / 1e6)
            times.sort()
            p99 = times[int(len(times) * 0.99) - 1]
            print(f"{name:<10}{dialect:<10}{statistics.median(times):>11.4f}{p99:>10.4f}{times[-1]:>10.4f}")


if __name__ == "__main__":
    main()
