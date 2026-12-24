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



## Architecture patterns and trade-offs

### A compiler with an intermediate plan

The contract becomes a plan, a tree of blocks such as `Scan`, `Join`, `Filter` and `Aggregate`, and only the last step turns the plan into SQL. This is the front end, middle end and back end of a classic compiler.

- **Rejected:** building the SQL string straight from the contract, or filling SQL templates.
- **Gain:** checks run on a tree, not on text. A new database touches only the back end, and a new contract key touches only the front end.
- **Cost:** more code and more concepts. A template version of the three questions would be a few hundred lines, against 2,618.

### A pipeline of steps ordered by what they need

Each step declares the values it `needs` and `provides`. `core/pass_runner.py` orders the steps with `graphlib`, and refuses at start-up when a value has no provider, has two providers, or the steps form a cycle.

- **Rejected:** a fixed list of function calls in `compiler.py`.
- **Gain:** a plug-in can add a step, such as a cost check after `verify`, without editing the compiler.
- **Cost:** the order is computed, not written down, so a reader must follow the `needs` names to see it.

### A microkernel with plug-ins

The core knows no contract key, database or model format. Extensions, dialects, strategies, measure kinds, rewrite rules, catalog adapters and steps all register through Python entry points. The built-in ones use the same entry points as `examples/plugin/`.

- **Rejected:** hard-coded imports of the five extensions and three dialects.
- **Gain:** a third party adds a database or a contract key as a separate package, without forking.
- **Cost:** indirection that five extensions and three dialects do not need yet. Discovery scans the installed entry points once per process. A broken plug-in fails at load time, not at import time.

### One folder per contract key

Each extension is a vertical slice: a manifest with the key, its JSON schema, its order and its errors, and code with `read`, `check` and `lower`. Extensions add parts to a shared builder, and the builder assembles one plan.

- **Rejected:** one large function that handles every key.
- **Gain:** a new key is a new folder. The other extensions and the core stay unchanged.
- **Cost:** keys that interact, such as `totals` with `compare`, need an agreed order and shared plan blocks. The manifest's `after` list carries that order, and the order can only grow by convention.

### Immutable plan and tree rewrites

Every plan block is a frozen dataclass. Rewrite rules and dialect strategies return a new tree through one `transform` function, and never change a block in place.

- **Rejected:** a mutable tree that each step edits.
- **Gain:** a step cannot break another step's input. The verify step can check the tree again after each rewrite, and equal inputs give equal trees, which keeps the output byte-identical.
- **Cost:** each rewrite copies the changed block and every block above it, so large plans allocate more. A call grows by about 37 µs per metric, and 200 metrics take about 8 ms of the 10 ms budget.

### Strategy pattern for database differences

A dialect profile, a TOML file, lists the features a database has and the version that added each one. When a feature is missing, `dialects/adapt.py` picks a `Strategy` that writes the same answer another way, such as `CASE WHEN` instead of `FILTER`. With no strategy left, it refuses.

- **Rejected:** `if dialect == "postgres"` branches in the printer.
- **Gain:** a new database is mostly data. A new fallback is one strategy, and every database that lacks the feature gets it.
- **Cost:** the profile can claim a feature the database lacks. `tests/integration/test_probes.py` runs each claimed feature against the real database to catch that.

### Decisions apart from printing

The adapt step makes every choice about the database. The printer in `dialects/printer.py` only spells the plan. A dialect changes spelling by overriding printer methods, as the MySQL example does for one method.

- **Rejected:** a printer that decides and prints in one pass.
- **Gain:** the printer has no branches to test per database. Every decision is in a tree that the verify step can check.
- **Cost:** two places to look when SQL looks wrong: adapt for what was chosen, the printer for how it was written.

### Layers enforced by a test

Each package may import only the layers below it, and `tests/architecture/test_boundaries.py` fails the build when an import crosses a boundary. Plug-in code imports only from `contract_sql.plugins`.

- **Rejected:** layers kept by convention only.
- **Gain:** the boundaries stay true as the code grows.
- **Cost:** a cross-layer shortcut is never allowed, even when it is the shortest path.

### Fail fast with named errors

Every step can stop the compile with a diagnostic that has a code, a place in the contract and a hint. A plan that fails `verify` is reported as a compiler bug, and no SQL is written.

- **Rejected:** best-effort SQL with warnings.
- **Gain:** a wrong number never looks like a right one. Callers can act on the error code.
- **Cost:** a contract that could get a close answer gets none.
