# Architecture

## End to end

```mermaid
flowchart TB
    subgraph caller["Caller"]
        IN["semantic model (JSON)<br/>contract (JSON)<br/>dialect name, such as postgres@13"]
    end

    subgraph api["Public API: contract_sql"]
        GEN["generate_sql(model, contract, dialect)<br/>compile_contract(...)"]
    end

    subgraph boot["Built once per process, on the first call"]
        EP[("Python entry points<br/>built-in and third-party packages")]
        REG["Registry<br/>extensions · dialects · strategies · measure kinds<br/>rewrite rules · catalog adapters · steps"]
        PIPE["Pipeline<br/>steps ordered by needs and provides"]
        EP --> REG --> PIPE
    end

    subgraph run["Run on every call"]
        direction TB
        S1["1 read<br/>JSON schema check per key<br/>extension.read"] -->|specs| S2
        S2["2 resolve<br/>catalog adapter builds the catalog<br/>extension.resolve"] -->|query| S3
        S3["3 check<br/>rules across keys<br/>extension.check"] -->|checked| S4
        S4["4 lower<br/>extension.lower adds parts<br/>PlanBuilder.build"] -->|plan| S5
        S5["5 rewrite<br/>rewrite rules"] -->|rewritten| S6
        S6["6 verify<br/>types and grain"] -->|verified| S7
        S7["7 adapt<br/>dialect profile and strategies<br/>catalog check, verify again"] -->|physical| S8
        S8["8 spell<br/>printer"]
    end

    subgraph out["Result"]
        SQL["SQL string"]
        LIN["lineage stamp<br/>versions, input hashes, rules and strategies used"]
        ERR["named error<br/>code, place in the contract, hint"]
    end

    IN --> GEN --> PIPE --> S1
    S8 --> SQL
    S8 --> LIN
    S1 & S2 & S3 & S4 & S6 & S7 -.->|refuse| ERR

    MODEL["semantic model"] -.-> S2
    EXT["extensions<br/>metrics · group_by · filters · compare · totals"] -.-> S1 & S2 & S3 & S4
    RW["rewrite rules"] -.-> S5
    DIA["dialect profile (TOML)<br/>features and versions"] -.-> S7
    STR["strategies<br/>FILTER or CASE WHEN<br/>GROUPING SETS or UNION ALL"] -.-> S7
    PR["printer and dialect overrides"] -.-> S8
```

Every value moves forward through one state dictionary. A step reads the names it needs and adds the names it provides, shown on the arrows. Nothing on the call path reads a file, the clock, the environment or the network, so the same three arguments always give the same bytes.

The plan in the middle has three forms:
- `plan`, after lower: blocks such as `Scan`, `Join`, `Filter`, `Aggregate` and `Compute`, with no extension name left;
- `verified`, after rewrite and verify: the same answer in a simpler shape, checked for types and grain;
- `physical`, after adapt: the plan with every construct in a form the chosen database accepts.

## System trade-offs

### Correctness before speed

The plan is checked twice: once in the verify step, and again inside adapt after the strategies change it. Every refusal stops the call. A typical call still takes 0.17 to 0.36 ms against a 10 ms budget, so the checks stay. If the budget were tight, the second check could move to the tests.

### A pure function with no cache

`generate_sql` keeps no state between calls except the registry. The resolve step builds the catalog from the semantic model on every call, and no compiled SQL is cached. This keeps the output a function of the three arguments only. The cost is repeated work: a caller with a large model and repeated contracts pays to read the model each time. A cache keyed on a hash of the model and the contract would remove that, at the price of memory and cache invalidation.

### The compiler never sees the database

The compiler works from the semantic model and the dialect profile alone. It cannot tell whether a table exists, whether a column holds what the model says, or whether a database really supports a feature its profile claims. The tests cover the last point by running a probe query for each claimed feature on DuckDB and Postgres. The first two depend on the semantic model being right.

### Extensible before simple

There are seven kinds of plug-in for five extensions and three dialects. Today a hard-coded version would be shorter and easier to read. The plug-in design pays off once a second team adds a contract key or a database without editing this package, and `examples/plugin/` shows that path works.

### Growth is linear in the contract

Each added metric costs about 37 µs, and 200 metrics take about 8 ms. Ten times the vocabulary in the semantic model costs little, because the catalog looks names up by key and finds join paths breadth first. Ten times the keys in one contract is the risk: at that size a call reaches the 10 ms budget.

### Readable SQL before shortest SQL

The output always has a fixed `ORDER BY`, column aliases and one subquery when a total row or computed columns need it. Two rewrite rules remove what is not needed. The SQL is longer than a hand-written query, but a reviewer can match each part to the contract.

### No types in the semantic model

The model names tables, columns and joins, not types. The compiler therefore compares periods as text and casts group labels to text for the total row. This keeps the model format small. The cost is casts in the SQL, which stop Postgres from using an index on those columns.

## Patterns and their trade-offs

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
