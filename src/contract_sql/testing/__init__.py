"""The conformance kit: functions for testing plug-ins. It holds no data. You bring your own
semantic model, database and sample contracts, from wherever your tests keep them.

    from contract_sql import Registry, testing

    cases = testing.load_cases("tests/contracts")            # your samples
    failures = testing.check(registry, "my_dialect", query, model, cases)
    assert not failures, "\\n".join(failures)

    assert testing.probe(registry.dialect("my_dialect"), execute) == []   # capabilities are real

A sample is two files side by side: <name>.json holds the contract, and <name>.rows.json
holds {"columns": [...], "rows": [[...], ...]}. load_cases() reads every sample under a
folder; the name of the folder a sample sits in is the extension it exercises.
"""

import json
import math
from dataclasses import dataclass
from pathlib import Path

from ..compiler import Compiler

ROWS = ".rows.json"


@dataclass(frozen=True)
class Case:
    extension: str  # the folder the sample sits in
    name: str
    contract: dict
    expected: dict  # {"columns": [...], "rows": [[...], ...]}


def load_cases(root):
    """Every sample under `root`, in path order."""
    found = []
    for rows in sorted(Path(root).rglob("*" + ROWS)):
        form = rows.with_name(rows.name[:-len(ROWS)] + ".json")
        found.append(Case(rows.parent.name, form.stem, json.loads(form.read_text()), json.loads(rows.read_text())))
    return found


def same_rows(actual, expected, tolerance=0.01):
    """Whether rows match, with numbers compared within `tolerance`."""
    if len(actual) != len(expected):
        return False
    for got, want in zip(actual, expected):
        if len(got) != len(want):
            return False
        for g, w in zip(got, want):
            if isinstance(w, (int, float)) and not isinstance(w, bool) and g is not None:
                if not math.isclose(float(g), w, abs_tol=tolerance):
                    return False
            elif g != w:
                return False
    return True


def check(registry, dialect, query, model, cases):
    """Failures, as messages, from compiling every case for `dialect` and running it through
    `query`, a function (sql) -> (columns, rows) on your database."""
    compiler = Compiler(registry)
    failures = []
    for case in cases:
        label = f"{case.extension}/{case.name} on {dialect}"
        try:
            sql = compiler.compile(model, case.contract, dialect).sql
            columns, rows = query(sql)
        except Exception as e:  # report every case, not just the first failure
            failures.append(f"{label}: {type(e).__name__}: {e}")
            continue
        if list(columns) != case.expected["columns"]:
            failures.append(f"{label}: columns {list(columns)}, expected {case.expected['columns']}")
        elif not same_rows([tuple(r) for r in rows], case.expected["rows"]):
            failures.append(f"{label}: rows {rows}, expected {case.expected['rows']}")
        if compiler.compile(model, _reverse_keys(case.contract), dialect).sql != sql:
            failures.append(f"{label}: SQL changes when the contract's keys are reordered")
    return failures


def probe(dialect, execute):
    """Failures, as messages, from running the probe query of every capability `dialect`
    claims through `execute`, a function (sql) -> None that raises when the engine refuses."""
    failures = []
    for capability in sorted(c for c in dialect.profile["capabilities"] if dialect.has(c)):
        query = dialect.probes.get(capability)
        if query is None:
            failures.append(f"{dialect.label} claims {capability} but has no probe for it")
            continue
        try:
            execute(query)
        except Exception as e:  # report every capability, not just the first
            failures.append(f"{dialect.label} claims {capability}, but the engine refused its probe: {e}")
    return failures


def _reverse_keys(value):
    if isinstance(value, dict):
        return {k: _reverse_keys(value[k]) for k in reversed(list(value))}
    if isinstance(value, list):
        return [_reverse_keys(v) for v in value]
    return value
