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
| The first call | A new Python process each time: import, first call, second call | 100 processes |
| Where the time goes | Contract B on duckdb, with each of the nine steps timed inside every call | 5000 per step |
| Stress test | 200 warm-up calls, then the timed calls, for each size | 1000 per size |
| `test_speed.py` | 1 warm-up call, then the timed calls, and it checks the median | 50 per case, 9 cases |

With 100 samples, p99 and p99.9 are both the slowest sample. With 1000 samples, p99.9 is the slowest. The numbers below are from an Apple M2 with Python 3.13, with other programs running. The load average was 2.6.

### Warm calls

These are all calls after the first, in milliseconds. 5 of the 30,000 calls went over 10 ms.

| Contract | Dialect | min | p50 | p90 | p95 | p99 | p99.9 | max |
|---|---|---|---|---|---|---|---|---|
| A | duckdb | 0.171 | 0.173 | 0.178 | 0.185 | 0.199 | 0.213 | 0.219 |
| A | postgres | 0.171 | 0.173 | 0.177 | 0.183 | 0.199 | 0.214 | 0.220 |
| B | duckdb | 0.347 | 0.357 | 0.376 | 0.394 | 0.496 | 1.275 | 1.434 |
| B | postgres | 0.346 | 0.362 | 0.420 | 0.480 | 1.257 | 4.023 | 11.935 |
| C | duckdb | 0.162 | 0.171 | 0.205 | 0.276 | 1.062 | 7.791 | 67.897 |
| C | postgres | 0.163 | 0.170 | 0.177 | 0.186 | 0.204 | 0.296 | 0.533 |

Up to p95, every row stays within 0.5 ms. The p50 for each contract is the same on both dialects, because the same nine steps run. B takes twice as long as A and C because it has the most plan blocks: two periods, the change, the percent change and a total row.

Past p99, a few calls take much longer, and 5 went over 10 ms. These come from the operating system pausing the process while other programs run, not from the compiler. The same calls with Python's garbage collector turned off spike in the same way, and the rows that get the slow calls change from run to run. On a quiet machine these spikes are rarer.

### The first call

The first call in a new process finds the plug-ins, imports their code and reads their TOML files. The compiler keeps the result, so later calls skip this setup. Times are in milliseconds.

| Stage | min | p50 | p90 | p95 | p99 | max |
|---|---|---|---|---|---|---|
| `import contract_sql` | 24.1 | 24.4 | 25.4 | 26.1 | 35.7 | 35.7 |
| First call | 5.69 | 5.80 | 6.05 | 6.61 | 13.0 | 13.0 |
| Second call | 0.41 | 0.42 | 0.43 | 0.44 | 0.46 | 0.46 |

The first call is under the budget up to p95. One of the 100 processes took 13.0 ms, and with 100 samples that one process is the p99. Most of the first call goes to reading files from disk, so it depends on the disk cache and on other programs.

Two choices keep the first call short. The registry lists the installed plug-ins with a single `entry_points()` call and picks each plug-in group out of that list, instead of scanning every installed package once per group. It reads each plug-in's package name from its `.dist-info` folder, because `ep.dist.name` would parse the package's METADATA file and import Python's `email` package.

A service pays this setup once, when the process starts. To keep the first request inside the budget too, call `generate_sql` once during start-up.

### Where the time goes

Contract B on duckdb, in microseconds. The share is each step's part of the summed p50s.

| Step | min | p50 | p90 | p95 | p99 | p99.9 | max | Share |
|---|---|---|---|---|---|---|---|---|
| read | 23.8 | 25.1 | 25.6 | 26.2 | 34.0 | 56.7 | 173.5 | 7% |
| resolve | 14.4 | 15.2 | 15.5 | 15.8 | 20.9 | 42.4 | 68.2 | 4% |
| check | 1.8 | 2.0 | 2.0 | 2.1 | 2.6 | 5.0 | 39.1 | 1% |
| lower | 30.1 | 31.6 | 32.4 | 34.2 | 43.5 | 75.8 | 364.5 | 9% |
| protect | 0.6 | 0.8 | 0.8 | 0.8 | 1.0 | 1.2 | 4.2 | 0% |
| rewrite | 44.0 | 46.0 | 46.9 | 49.1 | 59.6 | 86.2 | 98.8 | 14% |
| verify | 26.2 | 27.5 | 28.0 | 28.6 | 37.5 | 63.5 | 358.8 | 8% |
| adapt | 155.0 | 160.7 | 165.5 | 175.8 | 194.0 | 334.0 | 727.6 | 48% |
| spell | 28.4 | 29.7 | 30.4 | 32.2 | 41.5 | 62.9 | 217.3 | 9% |
| Total p50 | | 339 | | | | | | |

The adapt step takes almost half the time. It rewrites the plan for the database in one pass. Then it checks the result three times: every function and name against the database's profile, a gate for anything the database cannot print, and a second full run of the type checker. These checks are the reason the compiler never prints SQL that a database would answer differently. They could share one walk over the plan, but at a third of a millisecond per call that is not needed yet.

### Stress test: made-up contracts with many metrics

This test is not about the brief's contracts. A, B and C ask for one or two metrics each, and their times are in the tables above. This test answers a different question from the brief: what breaks if the vocabulary grows ten times.

The benchmark adds 200 made-up metrics, `m0` to `m199`, to the model. Each test contract asks for n of them, each metric with its own filter, grouped by region, filtered to 2026, with a total row. Times are in milliseconds.

| Made-up metrics per contract | min | p50 | p90 | p95 | p99 | max | Over 10 ms |
|---|---|---|---|---|---|---|---|
| 1 | 0.531 | 0.548 | 0.566 | 0.580 | 0.613 | 0.855 | 0 |
| 10 | 0.857 | 0.890 | 1.150 | 2.059 | 4.270 | 8.834 | 0 |
| 50 | 2.28 | 2.35 | 2.51 | 2.65 | 2.96 | 15.2 | 1 of 1000 |
| 200 | 7.84 | 7.97 | 8.28 | 8.71 | 9.98 | 17.5 | 9 of 1000 |

The time grows in a straight line, by about 40 µs for each metric. A real question asks for a handful of metrics, so a real contract stays far from the budget. At 200 metrics p99 is just under the budget, and 9 of the 1000 calls went over it. That is the real limit, because p50 is already 8 ms. The single slow call at 50 metrics is an operating-system pause like those in the warm table. At that size, adapt takes 48% of the time and read takes 16%. Merging adapt's three checks into one walk is the change to make first if contracts get that large.

## How this was built

I built this project with an AI coding assistant, Claude. I set the requirements and made the design decisions. The assistant drafted code, tests and documentation, and researched practices such as this repository's git workflow. I reviewed the changes, and the tests check every expected answer from the assignment.

The commit history was organised into logical commits after the work was finished. Each commit's date is the date it was made, not the date of the original work.
