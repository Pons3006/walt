# Architecture

Contract to SQL is a deterministic compiler for analytical queries. It accepts a JSON query contract, a semantic model and a SQL dialect, then returns SQL. The contract describes the requested answer using business terms. The semantic model maps those terms to tables, columns, aggregations and relationships.

The compiler runs locally using only the Python standard library. Question interpretation, database execution and result presentation belong to the caller. The original requirements are byte-identical SQL for repeated inputs and a compilation budget of 10 ms.

For setup and examples, see the [README](../README.md). For the package and file layout, see [Project structure](structure.md).

## 1. System boundary

```mermaid
flowchart TD
    C["Query contract"] --> W["Contract to SQL compiler"]
    M["Semantic model"] --> W
    D["SQL dialect and version"] --> W
    W --> R["SQL, plans and lineage"]
    W -.-> E["Diagnostic"]
    R --> DB["Database execution by caller"]
    DB --> A["Answer"]
```

The semantic model is the compiler's source of information about the database. The compiler does not inspect the actual schema, execute queries or obtain query plans from the database. The caller is responsible for supplying an accurate model, selecting a compatible dialect and executing the result.

Two entry points serve different callers.

| API | Returns |
|---|---|
| `generate_sql(model, contract, dialect)` | SQL string |
| `compile_contract(model, contract, dialect)` | `CompileResult` containing SQL, the verified logical plan, the adapted physical plan and lineage |

Both use the same compiler. The standard compiler is initialized lazily and reused across calls. A caller can also construct a separate `Compiler` with its own registry.

## 2. Compilation lifecycle

### Initialization

On the first call to the public API, the compiler discovers the built-in plug-ins, reads their manifests and dialect profiles, validates the registry and builds the pipeline. This initialization is shared by subsequent calls.

`Registry.standard()` loads plug-ins from the compiler's own distribution. Loading third-party packages requires an explicit registry choice, such as `Registry.discover(allow=...)`. Discovery can execute installed plug-in code, so the caller determines which packages to trust.

There are two independent dependency orders.

- The pipeline orders steps using their declared `needs` and `provides`. Missing providers, duplicate providers and dependency cycles are rejected when the pipeline is constructed.
- The registry orders extensions using the `after` dependencies in their manifests. This determines how extensions cooperate when building the plan.

### Per request

```mermaid
flowchart TD
    subgraph F["Front end"]
        R["Read"] --> S["Resolve"] --> C["Check"] --> L["Lower"]
    end
    subgraph M["Middle end"]
        RW["Rewrite"] --> V["Verify"]
    end
    subgraph B["Back end"]
        A["Adapt"] --> P["Spell"]
    end
    L -->|Logical plan| RW
    V -->|Verified plan| A
    P --> O["SQL"]
```

Each request starts with a fresh state dictionary containing `contract`, `model` and `dialect`. Steps read the values they need and add their results to that dictionary.

| Step | Responsibility | Main output |
|---|---|---|
| Read | Reject unknown contract fields, validate field schemas and parse extension-specific values. | `specs` |
| Resolve | Build a catalog from the semantic model and resolve metric and dimension names. | `query` |
| Check | Validate semantic rules across contract fields, such as the requirement for grouping before a grand total. | `checked` |
| Lower | Assemble predicates, joins, grouping keys, measures, sorting and output expressions into a logical plan. | `plan` |
| Rewrite | Apply rules intended to preserve the answer while simplifying the plan. | `rewritten`, `rewrites` |
| Verify | Check the logical plan for valid references, types and grain. | `verified` |
| Adapt | Select dialect strategies, check functions and identifier lengths, and verify the adapted plan. | `physical`, `target`, `used`, `strategies` |
| Spell | Render the physical plan with the dialect's printer. | `sql` |

After the pipeline succeeds, the compiler builds the lineage stamp and returns the result.

## 3. How the logical plan is built

The catalog resolves business names and searches for the shortest valid join paths from the fact table. Extensions contribute to a shared `PlanBuilder`, which assembles one tree of relational blocks and expressions. After lowering, the plan can be processed without knowledge of the original contract fields.

Consider [contract C](../tests/contracts/totals/C.json), which requests the number of unique orders by region, including a grand total.

```json
{
  "metrics": [{"name": "order_count"}],
  "group_by": ["region"],
  "totals": "grand"
}
```

```mermaid
flowchart TD
    S["Scan fact_sales"] --> J["Join dim_store"]
    J --> A["Aggregate distinct orders by region and grand total"]
    A --> O["Sort by total flag and region"]
    O --> C["Compute region label and order count"]
```

The `metrics` extension chooses the fact table and creates a distinct-count measure. The `group_by` extension creates the region key and sort order. The `totals` extension enables a separate total aggregation and labels its output. The builder inserts the required join.

This gives a concrete correctness requirement. The sample data has 4, 3 and 2 distinct orders in its three regions, but only 8 distinct orders overall. The total must be calculated over the original rows because an order can appear in more than one region.

The built-in plan blocks are frozen dataclasses. Rewrites and dialect strategies use tree transformations to produce revised plans. The verified logical plan expresses the intended computation independently of SQL syntax, while the physical plan expresses that computation using the constructs available in the chosen dialect.

## 4. Dialect adaptation

Dialect profiles describe supported capabilities, the versions that introduced them, identifier conventions, SQL types and function spellings. The ANSI profile supplies defaults inherited by the DuckDB and Postgres profiles.

The adapter selects the first compatible strategy for each construct. Registered plug-in strategies take precedence over built-in strategies.

| Logical construct | Native strategy | Fallback strategy |
|---|---|---|
| Conditional measure | `FILTER (WHERE ...)` | `CASE WHEN` inside the aggregation |
| Grand total | `GROUPING SETS` | Grouped and ungrouped aggregations with `UNION ALL` |
| Explicit null ordering | `NULLS FIRST/LAST` | Additional sort expression using `CASE` |
| Fractional division | Native division | Cast an operand to a real type |

For example, DuckDB supports both `FILTER` and `GROUPING SETS`. Postgres 9.4 supports `FILTER` but needs the `UNION ALL` strategy for totals. The ANSI profile uses the fallback forms for both.

The final dialect gate checks that unsupported constructs do not remain and runs the plan checker again. When a required capability, strategy or function spelling is unavailable, compilation fails with a diagnostic. The printer is responsible for rendering the selected plan, including identifier quoting and literal escaping.

## 5. Extension boundaries

The registry is the assembly point. Six plug-in kinds are discoverable through Python entry points, and pipeline steps can be supplied when constructing a registry.

| Extension point | Responsibility |
|---|---|
| Contract extension | Own a contract field, validate its value and contribute to the logical plan. |
| Catalog adapter | Convert a semantic model format into a common catalog. |
| Measure kind | Describe supported aggregations and how a measure can be combined into totals. |
| Rewrite rule | Simplify a logical plan. |
| Dialect | Describe a database's capabilities and SQL spelling. |
| Strategy | Express a logical construct in a form the target dialect supports. |
| Pipeline step | Add another stage through declared inputs and outputs. Steps are configured programmatically. |

Each built-in contract extension has a `manifest.toml` and an implementation. The manifest describes its field, schema, dependencies and requirements. Its implementation handles reading, resolving, semantic checking and lowering.

For instance, `compare` runs after `metrics` because it replaces each measure with conditional measures for the requested periods. `totals` runs after grouping, metrics and comparison so it can operate on their combined contributions.

The package boundaries keep database-specific behavior in `dialects/`, contract semantics in `extensions/`, and orchestration in `compiler/`. The core supplies the plan language, checker, diagnostics and pipeline runner. [Architecture tests](../tests/architecture/test_boundaries.py) check permitted imports, standard-library-only dependencies and the absence of contract-field names in the layers that process plans.

Third-party plug-ins use [`contract_sql.plugins`](../src/contract_sql/plugins.py) for the public plug-in types. The [example package](../examples/plugin/) demonstrates a separate contract extension and MySQL dialect registered without modifying the compiler.

## 6. Correctness and reproducibility

### Validation and failure handling

| Risk | Current safeguard |
|---|---|
| Invalid or unsupported contract | Manifest schema validation and extension-level checks. |
| Unknown metric or dimension names | Catalog resolution and named diagnostics. |
| Fan-out joins that multiply fact rows | Join paths restricted to declared many-to-one and one-to-one relationships. Ambiguous shortest paths are refused. |
| Incorrect aggregation grain or invalid expression references | Logical plan verification followed by verification after dialect adaptation. |
| Unsupported SQL constructs | Capability checks, strategy selection and the dialect gate. |
| Identifier or literal escaping | Dialect-aware SQL rendering and execution tests. |

The public `ContractError` hierarchy reports input and dialect refusals using stable error codes, messages and optional paths and hints. Internal plan failures use `CompilerBug` and `PlanInvalid`. Invalid plug-in configurations use `ExtensionConflict`. A failed compilation does not return a SQL result.

### Determinism and lineage

For a fixed compiler version, registry configuration and inputs, the intended output is byte-identical SQL. Registry discovery is ordered, extension and pipeline dependencies determine execution order, and the printer uses consistent formatting. Grouped queries include explicit sorting. The compiler does not cache catalogs or compiled SQL between requests.

The lineage stamp contains:

- Compiler version, dialect label (including its requested version, if any) and a dialect fingerprint.
- SHA-256 hashes of the contract and semantic model using canonical JSON object-key ordering.
- Model format, used extension versions and extension options.
- Applied rewrite rule names and selected dialect strategies.

Lineage helps correlate a compilation with its inputs and configuration. It is not a record of the database contents at execution time or a complete fingerprint of arbitrary third-party plug-in code.

### How the guarantees are tested

| Test layer | Evidence |
|---|---|
| Unit | Repeated calls, JSON object-key ordering, exact SQL golden files, refusals, lineage, checker and speed. |
| Integration | Expected result rows, generated contracts, joins, escaping and database capability probes. |
| Architecture | Import boundaries, extension and dialect registration, plug-in compatibility and type checking. |

DuckDB execution runs locally. Postgres execution is enabled through `WALT_PG_DSN`. Tests also use reduced DuckDB and Postgres dialect profiles to exercise fallback strategies.

## 7. Design decisions and trade-offs

| Decision | Benefit | Cost |
|---|---|---|
| Intermediate plan with separate verification and rendering | Shared correctness checks and database-independent analytical semantics. | More abstractions and tree traversals than SQL templates. |
| Dependency-ordered pipeline and registry | New integrations and stages can be configured with localized changes. | Discovery overhead, indirection and more interfaces to maintain. |
| Frozen plan blocks and explicit rewrites | Inspectable logical and physical plans with recorded rewrite choices. | Additional allocations for revised trees. |
| Capability-driven dialect strategies | One fallback can serve several dialects and database versions. | Claims and strategy equivalence need execution tests. |
| Compile from the semantic model alone | No database connection is needed during compilation. | Correctness depends on the accuracy of the supplied model. |
| No result or catalog cache | Simple request isolation and reproducibility. | Repeated model parsing and join-path searches. |
| Small semantic model without column types | Easier configuration. | Limited static validation and casts that may affect database query performance. |

### Performance

The [README benchmark](../README.md#speed) reports typical warm compilation times of 0.17–0.36 ms, against a 10 ms budget. The first call has extra registry initialization cost. The benchmark's stress case reaches a median of 7.91 ms for 200 filtered metrics with grouping and a grand total.

These figures are specific to the measured workload and provide no worst-case bound. Large contracts, complex relationship graphs and third-party plug-ins may have different costs. The speed test checks median warm-call latency, and `scripts/bench.py` measures cold starts, latency distributions and individual pipeline stages. Compilation latency is separate from the execution cost of generated SQL.

## 8. Current limits

- Metrics in one contract must share a fact table. Multi-fact queries and joins that can increase the fact grain are outside the current supported scope.
- The catalog trusts declared relationship cardinalities. It cannot verify uniqueness, column existence or physical types against live data.
- The plan checker has a limited type system. Base column types are unknown, and period comparisons use text casts.
- Dialect profiles and execution tests cover selected SQL features. They do not prove correctness on every database version, schema or input.
- Identifier validation currently rejects exact duplicate aliases, but case-insensitive alias collisions can still cause incorrect references in DuckDB. For example, comparing metrics aliased as `rev` and `REV` can return the same values for both. Dialect-aware collision checking remains a correctness improvement.
- New analytical features can often use the existing plan language. Features requiring new relational constructs or aggregation semantics may also need changes to the builder, checker, adapter and printer.

These limits define where the compiler's current checks end and where further validation or implementation is required.
