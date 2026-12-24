# Contract to SQL

A compiler that turns a question about business data into a SQL query.

Someone asks a question, such as "how much did we sell online this year?". An AI writes that question down as a small JSON document called a **contract**. The contract says which numbers to fetch, how to group them and which rows to keep. This compiler reads the contract and writes SQL for the chosen database. The database runs the SQL and returns the answer.

```
question  →  contract (JSON)  →  compiler  →  SQL  →  database  →  answer
```

The compiler always writes the same SQL for the same contract, and it doesn't call an AI or the network. If a contract asks for something the compiler can't answer correctly, it refuses with a clear error instead of guessing.

## An example

The question: "In 2026, how much revenue came from online sales, and how much in total?"

The contract:

```json
{
  "metrics": [
    { "name": "total_revenue", "as": "online_rev",
      "filters": [ { "field": "channel", "op": "=", "value": "Online" } ] },
    { "name": "total_revenue" }
  ],
  "filters": [
    { "field": "fiscal_year", "op": "=", "value": 2026 }
  ]
}
```

It asks for revenue twice. The first copy is named `online_rev` and counts online sales only. Both copies count 2026 only. The answer: online revenue is 420, and total revenue is 710.

## Setup

You need Python 3.11 or later.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

This installs the package `walt`, which you import as `contract_sql`. The compiler itself needs only Python's standard library. The `dev` extra installs DuckDB, which runs the queries in the demo and the tests, plus pytest, the Postgres driver and pyright. `pytest` runs pyright too, so a type error fails the tests.

## Quick start

Run the sample contracts. For each one you see the question, the SQL and the answer, checked against the expected answer:

```bash
python scripts/demo.py
```

It runs the five samples in `tests/contracts/`: the assignment's A, B and C first, then one extra sample each for filters and group_by. To run only some, name their files:

```bash
python scripts/demo.py tests/contracts/totals/C.json
```

Two options choose where the SQL runs and how it is worded:
- `--engine` is the database that runs the SQL: `duckdb`, the default, `postgres`, or `none` to print the SQL only;
- `--dialect` is the SQL wording, such as `ansi` or `postgres@9.4`. It defaults to the engine's name.

```bash
export WALT_PG_DSN="postgresql://user@localhost:5432/dbname"
python scripts/demo.py --engine postgres
python scripts/demo.py --engine postgres --dialect postgres@9.4    # an older version, without GROUPING SETS
python scripts/demo.py --engine none --dialect postgres            # see the SQL without a server
```

On Postgres, the demo loads the test data into a new schema, runs the queries there, and drops the schema at the end. The same `WALT_PG_DSN` variable makes `pytest` run every test on Postgres too.

Use the compiler from your own code:

```python
import json
from contract_sql import generate_sql

model = json.load(open("tests/fixtures/semantic_model.json"))    # describes the tables
contract = json.load(open("tests/contracts/metrics/A.json"))     # the question

sql = generate_sql(model, contract, "duckdb")
print(sql)
```

`generate_sql` takes three things:
- **the semantic model**, which says which tables exist, how they connect, and which numbers and categories can be asked for;
- **the contract**, which is the question;
- **the database name**: `"duckdb"`, `"postgres"` or `"ansi"`.

Run the tests:

```bash
pytest
```

## The three questions from the assignment

The assignment gives three contracts and their correct answers. The compiler gets all three right on DuckDB and on Postgres. Their files are in `tests/contracts/`.

### A. Online revenue and total revenue

"In 2026, how much revenue came from online sales, and how much in total?" This is the example at the top of this page.

| online_rev | total_revenue |
|---|---|
| 420 | 710 |

#### Output on DuckDB and Postgres

`python scripts/demo.py --engine duckdb` and `--engine postgres` both print these rows for A. The demo checks them against the expected answer.

```text
  online_rev  total_revenue
       420.0          710.0
```

<details><summary>SQL, the same for DuckDB and Postgres</summary>

```sql
SELECT
  SUM("fact_sales"."revenue") FILTER (WHERE "fact_sales"."channel" = 'Online') AS "online_rev",
  SUM("fact_sales"."revenue") AS "total_revenue"
FROM "fact_sales"
JOIN "dim_calendar" ON "fact_sales"."order_date" = "dim_calendar"."date"
WHERE "dim_calendar"."fiscal_year" = 2026
```

</details>

### B. Revenue by region, 2025 against 2026

"For each region, what was revenue in 2025 and 2026, how much did it change, and by what percent? Add a total row."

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

| region | 2025 | 2026 | change | percent |
|---|---|---|---|---|
| North | 100 | 250 | +150 | +150% |
| South | 200 | 370 | +170 | +85% |
| West | 150 | 90 | −60 | −40% |
| Total | 450 | 710 | +260 | +57.8% |

The total row's percent is 260 divided by 450, which is 57.8%. Adding up the three region percents would give 195%, which is wrong. The compiler works out the total row's percent from the total row's own numbers.

#### Output on DuckDB and Postgres

`python scripts/demo.py --engine duckdb` and `--engine postgres` both print these rows for B. The demo checks them against the expected answer.

```text
  region  total_revenue_2025  total_revenue_2026  total_revenue_delta  total_revenue_pct_change
   North               100.0               250.0                150.0                     150.0
   South               200.0               370.0                170.0                      85.0
    West               150.0                90.0                -60.0                     -40.0
   Total               450.0               710.0                260.0                      57.8
```

<details><summary>SQL for DuckDB</summary>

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

<details><summary>SQL for Postgres</summary>

```sql
SELECT
  CASE WHEN "_grp" = 1 THEN 'Total' ELSE "region" END AS "region",
  "total_revenue_2025",
  "total_revenue_2026",
  "total_revenue_2026" - "total_revenue_2025" AS "total_revenue_delta",
  (100.0 * ("total_revenue_2026" - "total_revenue_2025")) / NULLIF("total_revenue_2025", 0) AS "total_revenue_pct_change"
FROM (
  SELECT
    GROUPING(CAST("dim_store"."region" AS TEXT)) AS "_grp",
    CAST("dim_store"."region" AS TEXT) AS "region",
    SUM("fact_sales"."revenue") FILTER (WHERE CAST("dim_calendar"."fiscal_year" AS TEXT) = '2025') AS "total_revenue_2025",
    SUM("fact_sales"."revenue") FILTER (WHERE CAST("dim_calendar"."fiscal_year" AS TEXT) = '2026') AS "total_revenue_2026"
  FROM "fact_sales"
  LEFT JOIN "dim_store" ON "fact_sales"."store_id" = "dim_store"."store_id"
  JOIN "dim_calendar" ON "fact_sales"."order_date" = "dim_calendar"."date"
  WHERE CAST("dim_calendar"."fiscal_year" AS TEXT) IN ('2025', '2026')
  GROUP BY GROUPING SETS ((CAST("dim_store"."region" AS TEXT)), ())
) AS q
ORDER BY q."_grp", q."region" NULLS LAST
```

</details>

### C. Orders by region

"How many orders did each region have? Add a total row."

```json
{
  "metrics": [ { "name": "order_count" } ],
  "group_by": [ "region" ],
  "totals": "grand"
}
```

| region | orders |
|---|---|
| North | 4 |
| South | 3 |
| West | 2 |
| Total | 8 |

The regions add up to 9, but the total is 8. That is correct. Order O-203 bought from a North store and a South store, so it counts once in each region. In the total it is still one order. The compiler counts the total by counting distinct orders again over all rows, not by adding up the region rows.

#### Output on DuckDB and Postgres

`python scripts/demo.py --engine duckdb` and `--engine postgres` both print these rows for C. The demo checks them against the expected answer.

```text
  region  order_count
   North            4
   South            3
    West            2
   Total            8
```

<details><summary>SQL for DuckDB</summary>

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

<details><summary>SQL for Postgres</summary>

```sql
SELECT
  CASE WHEN "_grp" = 1 THEN 'Total' ELSE "region" END AS "region",
  "order_count"
FROM (
  SELECT
    GROUPING(CAST("dim_store"."region" AS TEXT)) AS "_grp",
    CAST("dim_store"."region" AS TEXT) AS "region",
    COUNT(DISTINCT "fact_sales"."order_id") AS "order_count"
  FROM "fact_sales"
  LEFT JOIN "dim_store" ON "fact_sales"."store_id" = "dim_store"."store_id"
  GROUP BY GROUPING SETS ((CAST("dim_store"."region" AS TEXT)), ())
) AS q
ORDER BY q."_grp", q."region" NULLS LAST
```

</details>

## How it works

The compiler doesn't write SQL straight from the contract. It first turns the contract into a **plan**, a plain description of the query that belongs to no particular database, such as "read sales, join stores, keep 2026, sum revenue per region". It checks the plan. Only at the end does it turn the plan into SQL for the chosen database.

For every folder and file and the rules between them, see [docs/structure.md](docs/structure.md).
For the architecture patterns and their trade-offs, see [docs/architecture.md](docs/architecture.md).

```mermaid
flowchart LR
    C[contract] --> R[read and check]
    M[semantic model] --> R
    R --> P[build the plan]
    P --> V[check the plan]
    V --> D[adapt to the database]
    D --> S[print SQL]
```

### The steps

| Step | What it does | Example |
|---|---|---|
| read | Checks that each part of the contract has the right shape. | `metrics` must be a list, and each item needs a `name`. |
| resolve | Looks up every name in the semantic model. | `total_revenue` means the sum of `fact_sales.revenue`. |
| check | Checks rules that span several parts of the contract. | A total row needs a `group_by`. |
| lower | Builds the plan. | "Join stores, keep 2026, sum revenue per region." |
| rewrite | Swaps in a simpler plan that gives the same answer. | `LEFT JOIN` becomes `JOIN` when the `WHERE` already drops sales with no match. An outer `SELECT` that only repeats its columns is dropped. |
| verify | Checks the finished plan for mistakes. | No join that counts the same sale twice. |
| adapt | Changes the plan to fit the chosen database. | Postgres 9.4 has no `GROUPING SETS`, so the total row is built another way. |
| spell | Prints the plan as SQL. | `SELECT ... FROM "fact_sales" LEFT JOIN ...` |

If any step finds a problem, the compiler stops with a named error and writes no SQL.

### Extensions

Each top-level key of the contract has its own **extension**: a folder of code that handles that key and nothing else.

```
src/contract_sql/extensions/
  metrics/     the numbers to fetch
  group_by/    how to split the rows
  filters/     which rows to keep
  compare/     periods side by side
  totals/      the total row
```

Each folder holds two files:
- `manifest.toml` says which contract key the extension reads, what a valid value looks like, when it runs, and which errors it can raise;
- `extension.py` reads that key and adds its part to the plan.

The core of the compiler doesn't know what "compare" or "totals" mean. It runs the extensions in order and joins their parts into one plan. A new kind of question is a new folder, and the core and the other extensions stay the same. [Adding a feature](#adding-a-feature) shows how `having` and a monthly trend would fit.

### Databases

Databases write SQL in slightly different ways. Each database has a short settings file in `src/contract_sql/dialects/profiles/` that lists what it supports. Postgres, for example, supports `FILTER` only from version 9.4.

When a database lacks a feature, the adapt step uses a plainer form that gives the same answer:

| What the plan needs | Preferred form | Plainer form |
|---|---|---|
| Sum only some rows | `SUM(x) FILTER (WHERE ...)` | `SUM(CASE WHEN ... THEN x END)` |
| A total row | `GROUP BY GROUPING SETS` | Two queries joined with `UNION ALL` |
| Blanks sorted last | `NULLS LAST` | An extra sort column |
| Division keeps decimals | `a / b` | `CAST(a AS DOUBLE PRECISION) / b` |

If no form fits, the compiler refuses with `DIALECT_UNSUPPORTED`. It never prints SQL that the database would reject or answer differently.

## Adding a feature

A new contract key is a new extension folder. Nothing that exists changes:

1. Make a folder in `src/contract_sql/extensions/` with a `manifest.toml` and an `extension.py`, like `totals/`.
2. In the manifest, name the key, its JSON schema, the extensions it runs after, and the errors it raises.
3. In `extension.py`, write `read` to turn the value into a spec, `check` for rules that span keys, and `lower` to add blocks to the plan.
4. Register the folder under `contract_sql.extensions` in `pyproject.toml`.
5. Add a sample contract with its expected rows to `tests/contracts/`. The tests then run it on every database.

The brief names two features. Neither needs a change to the core, the dialects or the other extensions.

### `having`

"Which regions made more than 300 in revenue?" The condition applies after the sums, not to the raw rows.

```json
"having": [ { "metric": "total_revenue", "op": ">", "value": 300 } ]
```

The extension would add a `Filter` block above the `Aggregate`, on the metric's output column. The printer would write it as a `WHERE` on the outer query, which every database accepts. It would refuse with `METRIC_UNKNOWN` when the metric is not one of the contract's metrics. Two combinations need a decision first. With `totals`, the condition must not drop the total row. With `compare`, the contract has to say which period the condition applies to.

### A monthly trend

"Revenue per month in 2026."

```json
"time_grain": { "field": "date", "grain": "month" }
```

The extension would add a group column made with the function `date_trunc_month`, and sort the rows by month, oldest first. The function list and the DuckDB and Postgres profiles already hold `date_trunc_month`, so the dialect layer needs nothing new. It would refuse with `DIMENSION_UNKNOWN` when the field is not a date, and with `DIALECT_UNSUPPORTED` when a database has no spelling for the grain. Each further grain, such as week or quarter, is one more entry in the function list and the profiles. Months with no sales need a decision before building: show them as 0, or leave them out.

### Other likely features

| Feature | Question | What it needs |
|---|---|---|
| Order and limit | "The top 5 stores by revenue." | The existing `Sort` block, plus a new `Limit` block. `LIMIT` against `FETCH FIRST` goes in the dialect profiles. Ties at the cut need a second sort key, so the output stays the same on every run. |
| Derived metrics | "Average order value." | A `Compute` block that divides the totals, never an average of per-row ratios. The formula may belong in the semantic model instead of the contract. |
| Share of total | "What percent of revenue came from each region?" | A new window block, `SUM(x) OVER ()`. A database without windows can join to a one-row total, as a fallback in the dialect layer. |
| Rank | "Rank stores by revenue within each region." | The same window block, with `RANK()` or `DENSE_RANK()`, chosen by the contract. |
| Rolling windows | "Revenue over the last three months." | The window block over the monthly trend's month column. Missing months need filling first, or a three-row window covers more than three months. |

## Speed

The brief sets a budget of 10 ms from contract in to SQL string out. A typical call takes 0.17 to 0.36 ms, about 30 times under the budget. To measure on your machine:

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

This test is not about the brief's contracts. A, B and C ask for one or two metrics each, and their times are in the tables above. This test answers a different question from the brief: what breaks if the vocabulary grows ten times.

The benchmark adds 200 made-up metrics, `m0` to `m199`, to the model. Each test contract asks for n of them, each metric with its own filter, grouped by region, filtered to 2026, with a total row. Times are in milliseconds.

| Made-up metrics per contract | min | p50 | p90 | p95 | p99 | max | Over 10 ms |
|---|---|---|---|---|---|---|---|
| 1 | 0.541 | 0.544 | 0.558 | 0.569 | 0.596 | 0.641 | 0 |
| 10 | 0.855 | 0.880 | 0.898 | 0.911 | 0.964 | 1.020 | 0 |
| 50 | 2.26 | 2.33 | 2.37 | 2.39 | 2.45 | 2.48 | 0 |
| 200 | 7.71 | 7.91 | 8.03 | 8.09 | 9.62 | 9.87 | 0 |

The time grows in a straight line, by about 37 µs for each metric. A real question asks for a handful of metrics, so a real contract stays far from the budget. At 200 metrics the slowest of 1000 calls takes 9.87 ms, just under the budget. That is the real limit, because p50 is already 7.9 ms. The adapt step is the largest of the eight steps, so merging its three checks into one walk is the change to make first if contracts get that large.

## How this was built

I built this project with an AI coding assistant, Claude. I set the requirements and made the design decisions. The assistant drafted code, tests and documentation, and researched practices such as this repository's git workflow. I reviewed the changes, and the tests check every expected answer from the assignment.

The commit history was organised into logical commits after the work was finished. Each commit's date is the date it was made, not the date of the original work.
