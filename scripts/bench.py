"""Measure how long generate_sql takes, from contract in to SQL string out.

Usage: python scripts/bench.py [runs]

It reports four things:
    cold start   a new process: import the package, then make the first call
    warm calls   the percentiles of every later call, for contracts A, B and C
    steps        where the time goes inside one call, step by step
    scaling      how the time grows with the number of metrics in a contract
"""

import dataclasses
import json
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

from contract_sql import Compiler, Registry, generate_sql, testing

TESTS = Path(__file__).parent.parent / "tests"
MODEL = json.loads((TESTS / "fixtures" / "semantic_model.json").read_text())
BRIEF = {case.name: case.contract for case in testing.load_cases(TESTS / "contracts")}
BUDGET_MS = 10.0

COLD = """
import json, sys, time
t0 = time.perf_counter()
from contract_sql import generate_sql
t1 = time.perf_counter()
generate_sql(json.loads(sys.argv[1]), json.loads(sys.argv[2]), "duckdb")
t2 = time.perf_counter()
generate_sql(json.loads(sys.argv[1]), json.loads(sys.argv[2]), "duckdb")
t3 = time.perf_counter()
print((t1 - t0) * 1e3, (t2 - t1) * 1e3, (t3 - t2) * 1e3)
"""


def timed(call, runs):
    """Milliseconds per call, sorted. The garbage collector stays on, as it is in real use."""
    for _ in range(min(runs, 200)):  # warm up
        call()
    times = []
    for _ in range(runs):
        start = time.perf_counter_ns()
        call()
        times.append((time.perf_counter_ns() - start) / 1e6)
    return sorted(times)


def pct(times, p):
    return times[min(len(times) - 1, int(len(times) * p))]


def cold_start():
    print("Cold start, contract B on duckdb, median of 7 new processes")
    rows = []
    for _ in range(7):
        out = subprocess.run([sys.executable, "-c", COLD, json.dumps(MODEL), json.dumps(BRIEF["B"])],
                             capture_output=True, text=True, check=True).stdout
        rows.append([float(x) for x in out.split()])
    imp, first, second = (statistics.median(col) for col in zip(*rows))
    print(f"  import contract_sql        {imp:8.2f} ms")
    print(f"  first call                 {first:8.2f} ms   finds the plug-ins and reads their TOML files")
    print(f"  second call                {second:8.2f} ms\n")


def warm(runs):
    print(f"Warm calls, {runs} runs each, in ms. Budget {BUDGET_MS:g} ms.")
    print(f"  {'contract':<9}{'dialect':<10}{'p50':>8}{'p90':>8}{'p99':>8}{'p99.9':>8}{'max':>8}{'over budget':>13}")
    for name in "ABC":
        for dialect in ("duckdb", "postgres"):
            t = timed(lambda: generate_sql(MODEL, BRIEF[name], dialect), runs)
            over = sum(x > BUDGET_MS for x in t)
            print(f"  {name:<9}{dialect:<10}{pct(t, .5):8.3f}{pct(t, .9):8.3f}{pct(t, .99):8.3f}"
                  f"{pct(t, .999):8.3f}{t[-1]:8.3f}{over:>13}")
    print()


def steps(runs):
    """Wrap each step of a fresh compiler with a timer. The library itself is not changed."""
    compiler = Compiler(Registry.standard())
    spent = {step.name: [] for step in compiler.pipeline.steps}

    def clock(step):
        def run(state):
            start = time.perf_counter_ns()
            out = step.run(state)
            spent[step.name].append((time.perf_counter_ns() - start) / 1e3)
            return out
        return dataclasses.replace(step, run=run)

    compiler.pipeline.steps = tuple(clock(s) for s in compiler.pipeline.steps)
    for _ in range(runs):
        compiler.compile(MODEL, BRIEF["B"], "duckdb")
    medians = {name: statistics.median(t) for name, t in spent.items()}
    total = sum(medians.values())
    print(f"Steps, contract B on duckdb, median of {runs} runs")
    for name, us in medians.items():
        print(f"  {name:<9}{us:8.1f} µs  {us / total:6.1%}  {'#' * round(40 * us / total)}")
    print(f"  {'total':<9}{total:8.1f} µs\n")


def big_model(metrics):
    """The brief's model with `metrics` extra sum metrics on fact_sales."""
    model = json.loads(json.dumps(MODEL))
    model["metrics"] += [{"name": f"m{i}", "agg": "sum", "expression": "revenue", "model": "fact_sales",
                          "measure_class": "additive"} for i in range(metrics)]
    return model


def scaling(runs):
    print("Scaling: n metrics, each with its own filter, by region, with a total row, on duckdb")
    print(f"  {'metrics':>8}{'p50 ms':>10}{'p99 ms':>10}{'µs per metric':>16}")
    model = big_model(200)
    for n in (1, 10, 50, 200):
        contract = {
            "metrics": [{"name": f"m{i}", "filters": [{"field": "channel", "op": "=", "value": "Online"}]}
                        for i in range(n)],
            "group_by": ["region"],
            "filters": [{"field": "fiscal_year", "op": "=", "value": 2026}],
            "totals": "grand",
        }
        t = timed(lambda: generate_sql(model, contract, "duckdb"), max(20, runs // n))
        print(f"  {n:>8}{pct(t, .5):10.3f}{pct(t, .99):10.3f}{pct(t, .5) * 1e3 / n:16.1f}")
    print()


def main():
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    print(f"{platform.machine()} {platform.system()}, Python {platform.python_version()}\n")
    cold_start()
    warm(runs)
    steps(runs)
    scaling(runs)


if __name__ == "__main__":
    main()
