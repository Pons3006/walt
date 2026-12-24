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

## How this was built

I built this project with an AI coding assistant, Claude. I set the requirements and made the design decisions. The assistant drafted code, tests and documentation, and researched practices such as this repository's git workflow. I reviewed the changes, and the tests check every expected answer from the assignment.

The commit history was organised into logical commits after the work was finished. Each commit's date is the date it was made, not the date of the original work.
