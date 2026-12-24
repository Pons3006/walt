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


## Design decisions and trade-offs

| Decision | Why | What it costs |
|---|---|---|
| Build a plan between the contract and the SQL, instead of filling a SQL template. | The checks run on a tree, not on text. Every database difference sits in one step, adapt. | More code: 2,618 lines where a template would be a few hundred. About 0.2 ms per call. |
| Join each dimension with `LEFT JOIN` by default. | The brief says a sale with no matching store still counts. | Every join starts as the slower, wider form. |
| Turn `LEFT JOIN` into `JOIN` when the `WHERE` compares a column of that table. | A comparison with `NULL` is never true, so the filter already drops those rows. The SQL then says what happens. | The rule must prove the answer stays the same. The verify step checks the plan again after every rewrite. |
| Follow only joins that keep one row per sale, and pick the shortest path. | A join that repeats a sale would count its revenue twice. | Many-to-many relationships, such as a sale with several promotions, are refused, not supported. |
| Compute each period with a conditional sum in one scan, `SUM(x) FILTER (WHERE period = ...)`. | One pass over the fact table. A region with sales in only one period still gets a row. | A contract with many periods gives a wide row and one sum per period. |
| Recompute the total row from the base rows with `GROUPING SETS`. | A distinct count must be counted again: 8 orders, not 4 + 3 + 2 = 9. The percent change is computed from the totals, never summed. | A database without `GROUPING SETS` gets a `UNION ALL` of two queries, which reads the fact table twice. |
| Compare periods as text, `CAST(fiscal_year AS VARCHAR) = '2025'`. | The semantic model declares no column types, and contracts give periods as strings. | The cast stops Postgres from using an index on the column. Column types in the model would remove it. |
| List each database's features in a TOML profile, with the version that added each one. | Adding a database or a version is a data change. The adapt step picks the preferred form, or a plainer form that gives the same answer, or refuses. | A wrong profile gives wrong SQL. `tests/integration/test_probes.py` runs a small query for each feature against the real database. |
| Refuse with a named error rather than guess. | A wrong number that looks right is worse than no number. | A contract that could get a close answer gets none, and the caller must fix the contract. |
| Register the built-in extensions and dialects through entry points, the way a third party would. | One path for built-in and outside code, and the boundary tests guard it. | More indirection than five extensions need. Each new process scans the installed entry points once, on its first call. |
| Sort every output with a fixed `ORDER BY`, with blanks last, and build SQL with no set or dictionary order. | The brief asks for byte-identical output on every run. | Every query pays for a sort, even when the caller does not need the order. |
| Use only the standard library at runtime: `tomllib`, `graphlib`, `dataclasses`. | Nothing to install, and nothing that can break the 10 ms budget at import. | Needs Python 3.11 or later. No SQL parser checks the output, so the tests run it on DuckDB and Postgres instead. |
