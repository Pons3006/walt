# Contract to SQL

The compiler translates structured analytical query contracts into deterministic SQL for DuckDB, PostgreSQL and ANSI SQL. It is designed for applications that use an AI or another caller to translate business questions into JSON, with a semantic model defining the available metrics, dimensions and relationships.

```mermaid
flowchart LR
    Q["Business question"] --> C["JSON contract"]
    C --> W["Compiler"]
    W --> S["SQL"]
    S --> D["Database"]
```

The compiler runs entirely locally with Python's standard library. It validates the contract, builds and verifies a dialect-independent plan, and renders SQL for the selected database. Database execution is handled by the caller.

| Assignment requirement | Approach |
|---|---|
| Deterministic SQL | Stable compilation pipeline and byte-for-byte golden tests. |
| Correct analytical results | Grain-preserving joins, conditional measures, recomputed totals and execution tests. |
| Multiple SQL dialects | Capability profiles with equivalent fallback strategies. |
| Extensibility | Registered extensions, dialects, measure kinds and rewrite rules. |
| Under 10 ms compilation | Recorded warm-call medians of approximately 0.17–0.36 ms for the assignment cases. |

## Quick start

Requires Python 3.11 or later. From the repository root, install the package and development dependencies.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python scripts/demo.py
```

The demo compiles the five sample contracts, executes them on an in-memory DuckDB database and checks the column names and result rows against their expected answers.

```text
5 of 5 answers match the expected answers.
```

To install only the compiler, use `pip install -e .`. The package is distributed as `walt` and imported as `contract_sql`.

### Python API

```python
import json
from pathlib import Path
from contract_sql import generate_sql

model = json.loads(Path("tests/fixtures/semantic_model.json").read_text())
contract = {
    "metrics": [{"name": "total_revenue"}],
    "group_by": ["region"],
}

sql = generate_sql(model, contract, "duckdb")
print(sql)
```

| Input | Description |
|---|---|
| Semantic model | Declares datasets, relationships, metrics and dimensions. See the [sample model](tests/fixtures/semantic_model.json). |
| Contract | Describes which metrics to return, grouping, filtering, comparisons and totals. |
| Dialect | Controls SQL syntax and capabilities, such as `duckdb`, `postgres`, `postgres@9.4` or `ansi`. |

For callers that need to inspect the plan or record how SQL was produced:

```python
from contract_sql import compile_contract

result = compile_contract(model, contract, "duckdb")
print(result.sql)
print(result.lineage)
```

The result includes the verified logical plan (`result.plan`), dialect-adapted plan (`result.physical`) and lineage containing input hashes, compiler version, dialect information and applied rules.

### Running against PostgreSQL

```bash
export WALT_PG_DSN="postgresql://user@localhost:5432/dbname"
python scripts/demo.py --engine postgres
python scripts/demo.py --engine postgres --dialect postgres@9.4
```

Use a database account with permission to create and drop schemas. The demo creates a temporary test schema, loads the sample data, checks the results and removes that schema on exit. The version-specific dialect example exercises the fallback without `GROUPING SETS`.

To compile without executing, or to run a single contract:

```bash
python scripts/demo.py --engine none --dialect postgres
python scripts/demo.py tests/contracts/totals/C.json
```

## Supported contracts

| Field | Purpose |
|---|---|
| `metrics` | Required list of metric names, with optional aliases and per-metric filters. Supports sum and distinct count. |
| `group_by` | Optional list of dimensions defining the output grain. |
| `filters` | Optional global dimension predicates. Operators include equality, inequality, range comparisons and `in`. |
| `compare` | Two or more periods side by side, optionally returning values, absolute changes and percentage changes. More than two periods require a base period. |
| `totals` | Optional grand total, recalculated from the underlying rows. Requires grouping. |

The semantic model resolves business names to columns and identifies the joins needed by a contract. All requested metrics must use the same fact table, with joins restricted to declared grain-preserving relationships.

## The three questions from the assignment

All examples below use the same [semantic model](tests/fixtures/semantic_model.json) and [sample data](tests/fixtures/data.sql). The SQL links point to the exact expected compiler output checked by the golden tests. The demo executes the contracts and compares them to the expected result files.

### A. Online revenue and total revenue

> In 2026, how much revenue came from online sales, and how much in total?

```json
{
  "metrics": [
    { "name": "total_revenue", "as": "online_rev",
      "filters": [ { "field": "channel", "op": "=", "value": "Online", "model": "fact_sales" } ] },
    { "name": "total_revenue" }
  ],
  "group_by": [],
  "filters": [
    { "field": "fiscal_year", "op": "=", "value": 2026, "model": "dim_calendar" }
  ]
}
```

The global year condition applies to both aggregations. The channel condition applies only to the measure named `online_rev`, so the two revenue figures can be retrieved in one query.

| online_rev | total_revenue |
|---:|---:|
| 420 | 710 |

Generated SQL (DuckDB and Postgres)

```sql
SELECT
  SUM("fact_sales"."revenue") FILTER (WHERE "fact_sales"."channel" = 'Online') AS "online_rev",
  SUM("fact_sales"."revenue") AS "total_revenue"
FROM "fact_sales"
JOIN "dim_calendar" ON "fact_sales"."order_date" = "dim_calendar"."date"
WHERE "dim_calendar"."fiscal_year" = 2026
```

[Contract](tests/contracts/metrics/A.json) · [Expected rows](tests/contracts/metrics/A.rows.json) · [DuckDB SQL](tests/golden/A.duckdb.sql) · [Postgres SQL](tests/golden/A.postgres.sql)

### B. Revenue by region, 2025 against 2026

> For each region, what was revenue in 2025 and 2026, how much did it change, and by what percent? Add a total row.

```json
{
  "metrics": [ { "name": "total_revenue" } ],
  "group_by": [ "region" ],
  "compare": {
    "dimension": "fiscal_year",
    "periods": [ "2025", "2026" ],
    "primary": "2026",
    "outputs": [ "values", "delta", "pct_change" ]
  },
  "totals": "grand"
}
```

| Region | 2025 | 2026 | Change | Percent |
|---|---:|---:|---:|---:|
| North | 100 | 250 | +150 | +150% |
| South | 200 | 370 | +170 | +85% |
| West | 150 | 90 | −60 | −40% |
| Total | 450 | 710 | +260 | +57.8% |

The grand total's percentage change is calculated from that row's own base and primary revenue values, using 260 ÷ 450 × 100. Percentage changes with a zero denominator return NULL.

<details>
<summary>Generated SQL for DuckDB</summary>

```sql
SELECT
  CASE WHEN "_grp" = 1 THEN 'Total' ELSE "region" END AS "region",
  "total_revenue_2025",
  "total_revenue_2026",
  "total_revenue_2026" - "total_revenue_2025" AS "total_revenue_delta",
  (100.0 * ("total_revenue_2026" - "total_revenue_2025")) / NULLIF("total_revenue_2025", 0) AS "total_revenue_pct_change"
FROM (
  SELECT
    GROUPING(CAST("dim_store"."region" AS VARCHAR)) AS "_grp",
    CAST("dim_store"."region" AS VARCHAR) AS "region",
    SUM("fact_sales"."revenue") FILTER (WHERE CAST("dim_calendar"."fiscal_year" AS VARCHAR) = '2025') AS "total_revenue_2025",
    SUM("fact_sales"."revenue") FILTER (WHERE CAST("dim_calendar"."fiscal_year" AS VARCHAR) = '2026') AS "total_revenue_2026"
  FROM "fact_sales"
  LEFT JOIN "dim_store" ON "fact_sales"."store_id" = "dim_store"."store_id"
  JOIN "dim_calendar" ON "fact_sales"."order_date" = "dim_calendar"."date"
  WHERE CAST("dim_calendar"."fiscal_year" AS VARCHAR) IN ('2025', '2026')
  GROUP BY GROUPING SETS ((CAST("dim_store"."region" AS VARCHAR)), ())
) AS q
ORDER BY q."_grp", q."region" NULLS LAST
```

</details>

[Contract](tests/contracts/compare/B.json) · [Expected rows](tests/contracts/compare/B.rows.json) · [DuckDB SQL](tests/golden/B.duckdb.sql) · [Postgres SQL](tests/golden/B.postgres.sql)

### C. Orders by region

> How many orders did each region have? Add a total row.

```json
{
  "metrics": [ { "name": "order_count" } ],
  "group_by": [ "region" ],
  "totals": "grand"
}
```

| Region | Orders |
|---|---:|
| North | 4 |
| South | 3 |
| West | 2 |
| Total | 8 |

Order O-203 appears in both North and South. The grouped counts sum to 9, while the independently recalculated distinct count over all input rows is 8.

<details>
<summary>Generated SQL for DuckDB</summary>

```sql
SELECT
  CASE WHEN "_grp" = 1 THEN 'Total' ELSE "region" END AS "region",
  "order_count"
FROM (
  SELECT
    GROUPING(CAST("dim_store"."region" AS VARCHAR)) AS "_grp",
    CAST("dim_store"."region" AS VARCHAR) AS "region",
    COUNT(DISTINCT "fact_sales"."order_id") AS "order_count"
  FROM "fact_sales"
  LEFT JOIN "dim_store" ON "fact_sales"."store_id" = "dim_store"."store_id"
  GROUP BY GROUPING SETS ((CAST("dim_store"."region" AS VARCHAR)), ())
) AS q
ORDER BY q."_grp", q."region" NULLS LAST
```

</details>

[Contract](tests/contracts/totals/C.json) · [Expected rows](tests/contracts/totals/C.rows.json) · [DuckDB SQL](tests/golden/C.duckdb.sql) · [Postgres SQL](tests/golden/C.postgres.sql)

Two additional examples cover [global filters](tests/contracts/filters/north_and_west_2026.json) and [grouping by channel](tests/contracts/group_by/by_channel.json).

## How it works

The compiler follows eight stages, from validation of the contract through SQL rendering.

```mermaid
flowchart TD
    C["Read and resolve"] --> V["Check and lower"]
    V --> R["Rewrite and verify"]
    R --> A["Adapt and spell"]
    A --> S["SQL and lineage"]
```

- Front end — validate the contract, resolve catalog names, check cross-field semantics and build the logical plan.
- Middle end — apply logical rewrites and verify types, references and aggregation grain.
- Back end — adapt the plan to the selected dialect, verify it again and render SQL.

SQL dialect profiles describe available capabilities and spellings. When an optional feature is absent, the adapter chooses a compatible strategy.

| Construct | Native form | Fallback |
|---|---|---|
| Conditional aggregation | `FILTER (WHERE ...)` | `CASE WHEN` within the aggregation |
| Grand total | `GROUPING SETS` | `UNION ALL` with an independent total aggregation |
| Null ordering | `NULLS FIRST/LAST` | Sort expression using `CASE` |
| Fractional division | Native division | Cast an operand to a real type |

See [Architecture](docs/architecture.md) for the lifecycle, plan language, extension boundaries, design trade-offs and known limitations. See [Project structure](docs/structure.md) for package and file responsibilities.

## Errors and validation

The compiler raises named errors for invalid contracts or unsupported features. Callers can handle these by catching `ContractError`.

```python
from contract_sql import ContractError, generate_sql

try:
    generate_sql(model, {"metrics": [{"name": "missing_metric"}]}, "duckdb")
except ContractError as error:
    print(error.code, error.path, error.hint)
```

This returns the `METRIC_UNKNOWN` error code and a pointer to the invalid contract field. Other examples include missing join paths, ambiguous joins, invalid totals and unsupported dialect features.

The compiler relies on the semantic model for database structure and relationship cardinality. It does not inspect the live database or guarantee the execution plan's performance. For current limits, including identifier collisions on case-insensitive databases, see [Architecture — Current limits](docs/architecture.md#8-current-limits).

## Adding a feature

The registry assembles the compiler from plug-ins. Each existing contract field has its own extension, with a manifest and Python implementation.

1. Define the contract schema and extension dependencies in a `manifest.toml`.
2. Implement the extension's `read`, `resolve`, `check` and `lower` behavior as needed.
3. Register the extension through the `contract_sql.extensions` entry-point group.
4. Provide sample contracts, expected result rows and tests.
5. Extend the plan language and renderer if the feature needs a construct that the existing plan cannot represent or print.

The [example plug-in package](examples/plugin/) demonstrates an independently installable extension and MySQL dialect. To try discovery:

```bash
pip install -e examples/plugin
```

```python
from contract_sql import Compiler, Registry

registry = Registry.discover(allow={"walt", "walt-example-plugin"})
compiler = Compiler(registry)
```

Discovery loads installed Python code. The allow-list lets callers select trusted packages. The standard public API loads built-in plug-ins only.

### Potential extensions

The following are proposed capabilities, outside the current contract schema.

| Feature | Approach and design considerations |
|---|---|
| `having` | Add post-aggregation filtering. Extend the builder and printer to support this placement of a filter, and define its interaction with comparisons and total rows. |
| Monthly trend | Group using the existing `date_trunc_month` function on a model-declared date dimension. Define validation of date types, empty-month behavior and chronological ordering. |
| Top N | Add a limit block and dialect spelling. Define tie-breaking so results remain deterministic. |
| Derived metrics | Compute formulas from aggregated measures, with explicit division and zero-denominator behavior. |
| Share of total, rank and rolling windows | Add window expressions or equivalent fallback plans, with clear ordering and missing-period semantics. |

## Tests

Run the suite from the repository root after installing the development dependencies.

```bash
pytest
```

| Suite | Coverage |
|---|---|
| Unit | Contract refusals, determinism, SQL golden files, plan checker, lineage, pipeline and warm-call latency. |
| Integration | Execution of sample contracts, generated contracts, joins, escaping and dialect capability probes. |
| Architecture | Import boundaries, plug-in registration, dialect profiles, extension composition and Pyright type checking. |

DuckDB execution tests run by default. Set `WALT_PG_DSN` to include Postgres execution tests. The reduced-capability profiles exercise SQL fallback strategies. Install the example plug-in package to include its discovery and conformance tests.

The [test fixtures](tests/fixtures/) and [contract cases](tests/contracts/) are shared by the demo and test suite.

## Speed

The assignment sets a 10 ms compilation budget. The recorded warm-call medians for the three assignment contracts range from 0.168 to 0.357 ms. These measurements cover compilation only. To reproduce the benchmark on your machine:

```bash
python scripts/bench.py          # 5000 timed calls per row; pass a number for more or fewer
pytest tests/unit/test_speed.py  # fails if a median call takes 10 ms or more
```

### How it is measured

Each call is timed with `time.perf_counter_ns()` just before and just after it, with the garbage collector on, as it is in real use. Each table gives the fastest call, the p50, p90, p95, p99 and p99.9, and the slowest call. A percentile is read off the sorted samples. For example, with 5000 samples p99.9 is the 5th-slowest call. The mean is left out because a few slow calls move it.

| Table | What runs | Timed samples |
|---|---|---|
| Warm calls | 200 warm-up calls, not counted, then the timed calls | 5000 per row, 30,000 in all |
| The first call | A new Python process each time: import, first call, second call | 100 processes: process 1 apart, 99 in the percentiles |
| Stress test | 200 warm-up calls, then the timed calls, for each size | 1000 per size |
| `test_speed.py` | 1 warm-up call, then the timed calls, and it checks the median | 50 per case, 9 cases |

With 99 or 100 samples, p99 and p99.9 are both the slowest sample. With 1000 samples, p99.9 is the slowest. The numbers below are from an Apple M2 with Python 3.13, on mains power, with other apps closed. The load average was 1.7. All the tables come from one run.

### Warm calls

These are all calls after the first, in milliseconds. None of the 30,000 calls went over 10 ms.

| Contract | Dialect | min | p50 | p90 | p95 | p99 | p99.9 | max |
|---|---|---|---|---|---|---|---|---|
| A | duckdb | 0.165 | 0.171 | 0.175 | 0.181 | 0.196 | 0.212 | 0.221 |
| A | postgres | 0.166 | 0.169 | 0.174 | 0.180 | 0.198 | 0.222 | 0.254 |
| B | duckdb | 0.344 | 0.355 | 0.373 | 0.385 | 0.408 | 0.473 | 0.579 |
| B | postgres | 0.344 | 0.357 | 0.376 | 0.388 | 0.417 | 0.528 | 0.552 |
| C | duckdb | 0.162 | 0.168 | 0.172 | 0.179 | 0.196 | 0.216 | 0.229 |
| C | postgres | 0.166 | 0.169 | 0.172 | 0.179 | 0.195 | 0.214 | 0.223 |

### The first call

The first call in a new process finds the plug-ins, imports their code and reads their TOML files. The compiler keeps the result, so later calls skip this setup. Times are in milliseconds.

Processes 2 to 100 find the package's files in the operating system's file cache:

| Stage | min | p50 | p90 | p95 | p99 | max |
|---|---|---|---|---|---|---|
| `import contract_sql` | 23.9 | 24.3 | 24.9 | 26.7 | 28.4 | 28.4 |
| First call | 5.68 | 5.77 | 6.05 | 6.24 | 7.64 | 7.64 |
| Second call | 0.41 | 0.42 | 0.44 | 0.46 | 0.58 | 0.58 |

Process 1 is the first of the run, and it usually reads the files from disk:

| Stage | Time |
|---|---|
| `import contract_sql` | 24.2 |
| First call | 10.1 |
| Second call | 0.47 |

### Stress test: made-up contracts with many metrics

This workload measures how compilation latency changes as the number of requested metrics increases.

The benchmark adds 200 made-up metrics, `m0` to `m199`, to the model. Each test contract asks for n of them, each metric with its own filter, grouped by region, filtered to 2026, with a total row. Times are in milliseconds.

| Made-up metrics per contract | min | p50 | p90 | p95 | p99 | max | Over 10 ms |
|---|---|---|---|---|---|---|---|
| 1 | 0.541 | 0.544 | 0.558 | 0.569 | 0.596 | 0.641 | 0 |
| 10 | 0.855 | 0.880 | 0.898 | 0.911 | 0.964 | 1.020 | 0 |
| 50 | 2.26 | 2.33 | 2.37 | 2.39 | 2.45 | 2.48 | 0 |
| 200 | 7.71 | 7.91 | 8.03 | 8.09 | 9.62 | 9.87 | 0 |

In this workload the observed growth is approximately linear, at 37 µs per additional metric. At 200 metrics the largest measured latency was 9.87 ms. This is a workload-specific result. The 10 ms target is assessed using warm-call medians in the automated tests, and neither the benchmark nor the tests establish a maximum latency for arbitrary contracts.

## How this was built

I built this project with an AI coding assistant, Claude. I set the requirements and made the design decisions. The assistant drafted code, tests and documentation, and researched practices such as this repository's git workflow. I reviewed the changes, and the tests check every expected answer from the assignment.

The commit history was organised into logical commits after the work was finished. Each commit's date is the date it was made, not the date of the original work.
