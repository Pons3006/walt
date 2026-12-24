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

The compiler itself needs only Python's standard library. The `dev` extra installs DuckDB, which runs the queries in the demo and the tests, plus pytest, the Postgres driver and pyright. `pytest` runs pyright too, so a type error fails the tests.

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

## How it works

The compiler doesn't write SQL straight from the contract. It first turns the contract into a **plan**, a plain description of the query that belongs to no particular database, such as "read sales, join stores, keep 2026, sum revenue per region". It checks the plan. Only at the end does it turn the plan into SQL for the chosen database.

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
| protect | Adds access rules that the contract can't remove. | "Only rows for this customer." None are set up by default. |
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

The core of the compiler doesn't know what "compare" or "totals" mean. It runs the extensions in order and joins their parts into one plan. A new kind of question is a new folder, and the core and the other extensions stay the same. `extensions/planned/` lists likely future extensions, such as `having` and a monthly trend. They are notes only, and nothing loads them.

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

## Speed

The brief sets a budget of 10 ms from contract in to SQL string out. A typical call takes 0.17 to 0.36 ms, about 30 times under the budget. Every call is timed with `time.perf_counter_ns`, with the garbage collector on, as it is in real use. To measure on your machine:

```bash
python scripts/bench.py          # 5000 runs per contract; pass a number for more or fewer
pytest tests/unit/test_speed.py  # fails if a median call takes 10 ms or more
```

The numbers below are from an Apple M2 with Python 3.13, with other programs running. The load average was 3.1.

### Warm calls

These are all calls after the first, 5000 per row, in milliseconds. None of the 30,000 calls went over 10 ms.

| Contract | Dialect | p50 | p90 | p99 | p99.9 | Slowest |
|---|---|---|---|---|---|---|
| A | duckdb | 0.173 | 0.183 | 0.221 | 0.235 | 0.451 |
| A | postgres | 0.173 | 0.179 | 0.205 | 0.257 | 0.416 |
| B | duckdb | 0.357 | 0.371 | 0.402 | 0.466 | 0.553 |
| B | postgres | 0.359 | 0.391 | 0.643 | 2.553 | 4.850 |
| C | duckdb | 0.168 | 0.176 | 0.207 | 0.358 | 0.547 |
| C | postgres | 0.169 | 0.183 | 0.334 | 2.864 | 5.589 |

The medians for each contract are the same on both dialects, because the same nine steps run. The slow calls of 2 to 6 ms on Postgres come from the operating system pausing the process while other programs run. On a quiet machine the slowest call stays under 1.2 ms on every row.

### The first call

The first call in a new process finds the plug-ins, imports their code and reads their TOML files. The compiler keeps the result, so later calls skip this setup. These figures are the median of 7 new processes:

| Stage | Time |
|---|---|
| `import contract_sql` | 25.9 ms |
| First call | 9.1 ms |
| Second call | 0.44 ms |

The first call used to take 14.2 ms, which was over the budget. A profile showed that the largest single cost was `ep.dist.name`. The registry asks each plug-in for the name of its package, and that property parses the package's METADATA file, which imports Python's `email` package. The registry now reads the name from the `.dist-info` folder instead, which saved about 5 ms. It falls back to `ep.dist.name` if a Python version lacks that.

A service pays this setup once, when the process starts. To keep the first request fast as well, call `generate_sql` once during start-up.

### Where the time goes

Contract B on duckdb, median of 5000 calls:

| Step | Time | Share |
|---|---|---|
| read | 25.0 µs | 7% |
| resolve | 14.8 µs | 4% |
| check | 2.0 µs | 1% |
| lower | 31.3 µs | 9% |
| protect | 0.8 µs | 0% |
| rewrite | 45.7 µs | 14% |
| verify | 27.2 µs | 8% |
| adapt | 159.8 µs | 48% |
| spell | 29.6 µs | 9% |
| Total | 336 µs | |

The adapt step takes almost half the time. It rewrites the plan for the database in one pass. Then it checks the result three times: every function and name against the database's profile, a gate for anything the database cannot print, and a second full run of the type checker. These checks are the reason the compiler never prints SQL that a database would answer differently. They could share one walk over the plan, but at a third of a millisecond per call that is not needed yet.

### Larger contracts

The brief asks what breaks if the vocabulary grows ten times. To test that, the benchmark adds 200 metrics to the model. Each contract asks for n of them, each metric with its own filter, grouped by region, filtered to 2026, with a total row.

| Metrics | p50 | p99 | Per metric |
|---|---|---|---|
| 1 | 0.55 ms | 0.62 ms | 546 µs |
| 10 | 0.88 ms | 1.00 ms | 88 µs |
| 50 | 2.36 ms | 2.96 ms | 47 µs |
| 200 | 8.94 ms | 17.1 ms | 45 µs |

The time grows in a straight line, by about 45 µs for each metric. A real question asks for a handful of metrics, so this leaves a wide margin. A contract with about 200 metrics reaches the budget, and the slowest of those calls already pass it. At 200 metrics, adapt takes 48% of the time and read takes 16%. Merging adapt's three checks into one walk is the change to make first if contracts get that large.

## How this was built

I built this project with an AI coding assistant, Claude. I set the requirements and made the design decisions. The assistant drafted code, tests and documentation, and researched practices such as this repository's git workflow. I reviewed the changes, and the tests check every expected answer from the assignment.

The commit history was organised into logical commits after the work was finished. Each commit's date is the date it was made, not the date of the original work.
