# Project structure

## What the project is

`walt` is a Python library with one function: `generate_sql(semantic_model, contract, dialect) -> str`. A contract is a JSON form that says which metrics, grouped by what, filtered how. The function turns it into SQL for DuckDB, Postgres or ANSI SQL.

The brief sets two hard limits:
- under 10 ms per call;
- byte-identical output on every run.

The library uses only the Python standard library at runtime. It is packaged with setuptools in a `src` layout. The package installs as `walt` and imports as `contract_sql`.

## Layout

```
walt/
├── pyproject.toml          packaging, entry points for the built-in plug-ins, pytest and pyright settings
├── README.md               setup, quick start, the brief's 3 questions with DuckDB and Postgres output,
│                           how it works, adding a feature, speed
├── docs/structure.md       this file
├── .gitignore
│
├── src/contract_sql/       the library
│   ├── __init__.py         public API: generate_sql, compile_contract, the named errors
│   ├── plugins.py          the public plug-in API: plug-in code imports only from here
│   ├── py.typed
│   │
│   ├── core/               knows no extension, dialect or table
│   │   ├── plan_language/  blocks.py (Scan, Join, Filter, Aggregate, Sort, Compute, expressions)
│   │   │                   builder.py (extensions add parts, build() assembles the plan)
│   │   ├── checker.py      gives each plan column a type and checks the grain
│   │   ├── diagnostics.py  named errors: code, place in the contract, hint
│   │   ├── form_schema.py  validates contract fields against manifest JSON schemas
│   │   └── pass_runner.py  orders steps by what each needs and provides (graphlib)
│   │
│   ├── catalog/            the semantic model: names to tables and columns, join paths
│   │   ├── catalog.py
│   │   └── json_model.py   reads the JSON model format
│   ├── measures/kinds.py   how a number totals: additive (sum) or distinct_count (count again)
│   │
│   ├── extensions/         one folder per contract key
│   │   ├── base.py         Extension and Manifest classes
│   │   ├── __init__.py     loads extension folders
│   │   ├── metrics/        each folder: manifest.toml (key, schema, order, errors)
│   │   ├── group_by/                    and extension.py (read, check, lower)
│   │   ├── filters/
│   │   ├── compare/
│   │   └── totals/
│   │
│   ├── rewrites/           rewrite rules: plans that read better and give the same answer
│   │   └── built_in.py     inner_join_when_filtered, skip_plain_outer_select
│   │
│   ├── dialects/           everything about one database
│   │   ├── profiles/       ansi.toml, duckdb.toml, postgres.toml: capabilities, versions, functions, spelling
│   │   ├── base.py         Dialect: loads a profile, handles versions such as postgres@9.4
│   │   ├── adapt.py        fits the plan to a database: picks a strategy per construct, refuses if none fits
│   │   └── printer.py      prints the plan as SQL; makes no decisions
│   │
│   ├── steps/              the 8 pipeline steps, each a Step(name, needs, provides, run)
│   │                       read, resolve, check, lower, rewrite, verify, adapt, spell
│   │
│   ├── compiler/
│   │   ├── registry.py     finds plug-ins through entry points; add(), configure(), load()
│   │   ├── compiler.py     the pass runner over the registry's steps
│   │   └── lineage.py      a stamp of versions and input hashes for each compile
│   │
│   └── testing/            a conformance kit for plug-in authors: run sample contracts, compare rows
│
├── tests/
│   ├── conftest.py         fixtures: the model, contracts A, B and C, one database per dialect
│   ├── helpers.py
│   ├── engines.py          DuckDB, and Postgres when WALT_PG_DSN is set; shared with the demo
│   ├── fixtures/           data.sql (the brief's data), semantic_model.json
│   ├── contracts/          5 folders, one per extension: <name>.json, .rows.json (expected answer), .question.txt
│   ├── golden/             18 expected SQL files: A, B and C × 6 dialect variants, byte for byte
│   ├── unit/               checker, pass runner, refusals, determinism, lineage, speed
│   ├── integration/        joins, escaping, examples, 120 random contracts checked against DuckDB, dialect probes
│   └── architecture/       import boundaries, dialects, extensions, plug-ins, rewrite slot, pyright
│
├── examples/plugin/        a separate installable package, walt-example-plugin
│   ├── pyproject.toml      registers through entry points, as a third party would
│   ├── src/contract_sql_example/
│   │   ├── mysql.py, mysql.toml   a MySQL dialect: a profile plus one printer override
│   │   └── note/                  a small extension
│   └── tests/              its sample contract and expected MySQL SQL
│
└── scripts/
    ├── demo.py             runs the sample contracts on DuckDB or Postgres and checks the answers
    └── bench.py            cold start, warm-call percentiles, time per step, stress test
```

## Design rules

- **Layers.** Each package may import only the layers below it, and `tests/architecture/test_boundaries.py` enforces this:
  - `core` imports nothing else in the package;
  - `catalog` and `measures` import `core`;
  - `extensions` and `rewrites` import `core` and `catalog`;
  - `dialects` imports `core`;
  - `steps` imports `core`, `catalog` and `dialects`;
  - `compiler` wires everything together.
- **Plug-ins.** There are seven kinds: extensions, dialects, strategies, measure kinds, rewrite rules, catalog adapters and steps. The built-in ones register through the same entry points a third-party package would use.
- **Dialect boundary.** Adding a database means a TOML profile plus printer overrides. The code that understands contracts does not change.
- **Extension boundary.** Adding a contract key means adding a folder. The core and the other extensions do not change.
- **Failure.** Every refusal is a named error. A plan that fails a check is a compiler bug, and no SQL is written.
- **Determinism.** The expected SQL files are compared byte for byte. The output was the same across 100 processes, each with a different hash seed.

## Tooling and checks

- One command each: `pip install -e ".[dev]"`, `pytest` and `python scripts/demo.py`.
- `pytest` runs every test and pyright. 481 tests pass on DuckDB, and 601 with Postgres.
- The git history uses short-lived branches merged with `--no-ff`, and each commit passes the tests on its own.

## Known gaps

- There is no CI workflow, so the tests run only locally.
- There is no linter in the dev dependencies.
- `compiler/registry.py`, at 258 lines, is the largest module.
