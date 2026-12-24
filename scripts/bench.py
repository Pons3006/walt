"""Measure how long generate_sql takes, from contract in to SQL string out.

Usage: python scripts/bench.py [runs]

It reports four things:
    cold start   a new process: import the package, then make the first call
    warm calls   the percentiles of every later call, for contracts A, B and C
    steps        where the time goes inside one call, step by step
    stress test  made-up contracts with 1 to 200 metrics, not the brief's contracts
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
    """Milliseconds per call. The garbage collector stays on, as it is in real use."""
    for _ in range(min(runs, 200)):  # warm up
        call()
    times = []
    for _ in range(runs):
        start = time.perf_counter_ns()
        call()
        times.append((time.perf_counter_ns() - start) / 1e6)
    return times


# The standard latency summary: the fastest call, the percentiles, the slowest call.
STATS = (("min", 0), ("p50", .5), ("p90", .9), ("p95", .95), ("p99", .99), ("p99.9", .999), ("max", 1))
HEADER = "".join(f"{name:>8}" for name, _ in STATS)


def summary(times):
    """The STATS values of a list of times, nearest-rank percentiles."""
    times = sorted(times)
    return [times[min(len(times) - 1, int(len(times) * q))] for _, q in STATS]


def row(times, digits):
    return "".join(f"{x:8.{digits}f}" for x in summary(times))


def cold_start(processes=100):
    """The first process of a run usually reads the package's files from disk. The others find
    them in the operating system's file cache. The two cases are reported apart."""
    print(f"Cold start, contract B on duckdb, {processes} new processes, in ms")
    rows = []
    for _ in range(processes):
        out = subprocess.run([sys.executable, "-c", COLD, json.dumps(MODEL), json.dumps(BRIEF["B"])],
                             capture_output=True, text=True, check=True).stdout
        rows.append([float(x) for x in out.split()])
    stages = ("import contract_sql", "first call", "second call")
    print(f"  Processes 2 to {processes}, files in the file cache")
    print(f"  {'stage':<22}{HEADER}")
    for stage, col in zip(stages, zip(*rows[1:])):
        print(f"  {stage:<22}{row(col, 2)}")
    print("  Process 1, the first of the run, files usually read from disk")
    for stage, x in zip(stages, rows[0]):
        print(f"  {stage:<22}{x:8.2f}")
    print()


def warm(runs):
    print(f"Warm calls, {runs} runs each, in ms. Budget {BUDGET_MS:g} ms.")
    print(f"  {'contract':<9}{'dialect':<10}{HEADER}{'over budget':>13}")
    for name in "ABC":
        for dialect in ("duckdb", "postgres"):
            t = timed(lambda: generate_sql(MODEL, BRIEF[name], dialect), runs)
            print(f"  {name:<9}{dialect:<10}{row(t, 3)}{sum(x > BUDGET_MS for x in t):>13}")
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
    p50 = {name: statistics.median(t) for name, t in spent.items()}
    total = sum(p50.values())
    print(f"Steps, contract B on duckdb, {runs} runs, in µs. Share is of the summed p50s.")
    print(f"  {'step':<9}{HEADER}{'share':>8}")
    for name, t in spent.items():
        print(f"  {name:<9}{row(t, 1)}{p50[name] / total:8.1%}")
    print(f"  {'total p50':<9}{total:8.1f}\n")


def big_model(metrics):
    """The brief's model with `metrics` extra sum metrics on fact_sales."""
    model = json.loads(json.dumps(MODEL))
    model["metrics"] += [{"name": f"m{i}", "agg": "sum", "expression": "revenue", "model": "fact_sales",
                          "measure_class": "additive"} for i in range(metrics)]
    return model


def scaling(runs=1000):
    print(f"Stress test, made-up contracts, not the brief's: n of 200 added metrics, each with its own filter, "
          f"by region, with a total row, on duckdb, "
          f"{runs} runs each, in ms")
    print(f"  {'metrics':>8}{HEADER}{'over budget':>13}")
    model = big_model(200)
    for n in (1, 10, 50, 200):
        contract = {
            "metrics": [{"name": f"m{i}", "filters": [{"field": "channel", "op": "=", "value": "Online"}]}
                        for i in range(n)],
            "group_by": ["region"],
            "filters": [{"field": "fiscal_year", "op": "=", "value": 2026}],
            "totals": "grand",
        }
        t = timed(lambda: generate_sql(model, contract, "duckdb"), runs)
        print(f"  {n:>8}{row(t, 3)}{sum(x > BUDGET_MS for x in t):>13}")
    print()


def main():
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    print(f"{platform.machine()} {platform.system()}, Python {platform.python_version()}\n")
    cold_start()
    warm(runs)
    steps(runs)
    scaling()


if __name__ == "__main__":
    main()
