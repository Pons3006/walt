"""The dialect layer: profiles as data with inheritance and versions, strategies chosen
in a fixed order, the catalog checks, the gate, and a printer that only prints."""

from dataclasses import replace

import pytest

from contract_sql import Compiler, CompilerBug, DialectUnsupported, ExtensionConflict, UnknownDialect
from contract_sql.dialects import (ANSI, BUILT_IN_STRATEGIES, DUCKDB, GROUPING_SETS, NULLS_ORDERING, POSTGRES,
                                   Strategy, adapt, load_dialect, spell)
from contract_sql.plugins import Aggregate, Arith, Col, Compute, Func, Measure, Ref, Scan, Sort, SortKey
from helpers import CASE, STANDARD

C = CASE["C"].contract
REVENUE = {"metrics": [{"name": "total_revenue"}]}


def compile_for(dialect, contract=C, registry=STANDARD, model=None):
    from helpers import MODEL
    return Compiler(registry).compile(model or MODEL, contract, dialect)


# Profiles


def test_a_child_profile_states_only_what_differs():
    assert POSTGRES.functions["count_distinct"] == ANSI.functions["count_distinct"]
    assert POSTGRES.types == {"text": "TEXT", "real": "DOUBLE PRECISION"}
    assert DUCKDB.types == ANSI.types
    assert POSTGRES.spelling == ANSI.spelling


def test_versions_decide_capabilities():
    assert POSTGRES.at("9.4").has("filter_clause") and not POSTGRES.at("9.4").has(GROUPING_SETS)
    assert POSTGRES.at("9.5").has(GROUPING_SETS)
    assert POSTGRES.has(GROUPING_SETS)  # no version means the newest
    old = compile_for("postgres@9.4").sql
    assert "UNION ALL" in old and "GROUPING SETS" not in old and "NULLS LAST" in old
    assert "GROUPING SETS" in compile_for("postgres@9.5").sql


@pytest.mark.parametrize("name, hint", [
    ("postgres@8.4", "supports versions 9.0 and later"),
    ("postgres@nine", "not a version number"),
    ("duckdb@1.1", "duckdb has no versions"),
    ("oracle@19", "known: ansi, duckdb, postgres"),
])
def test_bad_versions_are_refused_by_name(name, hint):
    with pytest.raises(UnknownDialect) as e:
        compile_for(name)
    assert hint in str(e.value)


def test_lineage_names_the_dialect_version_profile_and_strategies():
    new, old = compile_for("postgres").lineage, compile_for("postgres@9.4").lineage
    assert (new["dialect"], old["dialect"]) == ("postgres", "postgres@9.4")
    assert new["dialect_sha256"] != old["dialect_sha256"]
    assert "grand_total:grouping_sets" in new["strategies"]
    assert "grand_total:union_all" in old["strategies"]


# Strategies


def test_ansi_uses_every_plain_form():
    result = compile_for("ansi", CASE["B"].contract)
    # The percent change divides 100.0 * delta, which already keeps the fraction.
    assert result.lineage["strategies"] == ["conditional_measure:case_when", "division:native",
                                            "grand_total:union_all", "null_order:case_key"]
    for form in ("FILTER", "GROUPING", "NULLS"):
        assert form not in result.sql


def test_a_plugin_strategy_comes_before_the_built_in_ones():
    # A dialect owner who knows the engine puts nulls last on ascending sorts by default.
    default_last = Strategy("null_order", "engine_default", dialects=("ansi",),
                            condition=lambda sort, d: all(k.nulls in (None, "last") and not k.descending
                                                          for k in sort.keys),
                            apply=lambda sort, d: replace(sort, keys=tuple(replace(k, nulls=None) for k in sort.keys)))
    result = compile_for("ansi", registry=STANDARD.add(strategies=[default_last]))
    assert "IS NULL" not in result.sql
    assert "null_order:engine_default" in result.lineage["strategies"]
    assert "IS NULL" in compile_for("ansi").sql  # other registries are unchanged


def test_the_gate_catches_a_strategy_that_lies():
    pretend = Strategy("grand_total", "pretend", dialects=("ansi",))  # keeps GROUPING SETS on ansi
    with pytest.raises(CompilerBug, match="cannot print"):
        compile_for("ansi", registry=STANDARD.add(strategies=[pretend]))


def test_no_fitting_strategy_is_a_named_refusal():
    natives = tuple(s for s in BUILT_IN_STRATEGIES if s.apply is None)
    plan = compile_for("duckdb").plan
    with pytest.raises(DialectUnsupported, match="a grand total row is not available on ansi"):
        adapt(plan, ANSI, natives)


@pytest.mark.parametrize("strategy, mentions", [
    (Strategy("pivot", "x"), "unknown construct 'pivot'"),
    (Strategy("grand_total", "x", needs=("rollup",)), "unknown capability 'rollup'"),
    (Strategy("grand_total", "union_all"), "two strategies for 'grand_total' are named 'union_all'"),
])
def test_bad_strategies_are_refused_at_start_up(strategy, mentions):
    with pytest.raises(ExtensionConflict, match=mentions):
        STANDARD.add(strategies=[strategy])


# Catalog: functions, names, division


def month_plan():
    month = Func("date_trunc_month", (Col("dim_calendar", "date"),))
    return Compute(Aggregate(Scan("dim_calendar"), (("month", month),), ()), (("month", Ref("month")),))


def test_a_function_is_spelled_from_the_catalog_or_refused():
    physical, _ = adapt(month_plan(), DUCKDB, BUILT_IN_STRATEGIES)
    assert "date_trunc('month', \"dim_calendar\".\"date\") AS \"month\"" in spell(physical, DUCKDB)
    with pytest.raises(DialectUnsupported, match="function 'date_trunc_month' has no spelling in ansi"):
        adapt(month_plan(), ANSI, BUILT_IN_STRATEGIES)


def test_names_longer_than_the_dialect_allows_are_refused():
    long_names = STANDARD.configure(compare={"value_column": "{metric}_" + "x" * 50 + "_{period}"})
    contract = {**REVENUE, "compare": {"dimension": "fiscal_year", "periods": ["2025", "2026"], "primary": "2026"}}
    compile_for("duckdb", contract, long_names)  # DuckDB allows 128
    with pytest.raises(DialectUnsupported, match="postgres allows 63"):
        compile_for("postgres", contract, long_names)


def ratio_plan():
    """SUM(fiscal_year) / COUNT(DISTINCT date): an integer divided by an integer."""
    years = Measure("years", "sum", Col("dim_calendar", "fiscal_year"))
    days = Measure("days", "count_distinct", Col("dim_calendar", "date"))
    ratio = Arith("/", Ref("years"), Ref("days"))
    return Compute(Aggregate(Scan("dim_calendar"), (), (years, days)), (("ratio", ratio),))


def test_division_keeps_the_fraction_on_every_engine(db):
    from helpers import Postgres
    dialect = STANDARD.dialect("postgres" if isinstance(db, Postgres) else "duckdb")
    physical, used = adapt(ratio_plan(), dialect, BUILT_IN_STRATEGIES)
    years, days = db.rows("SELECT SUM(fiscal_year), COUNT(DISTINCT date) FROM dim_calendar")[0]
    assert db.rows(spell(physical, dialect))[0][0] == pytest.approx(years / days)
    expected = "division:as_real" if dialect.semantics["integer_division"] == "truncates" else "division:native"
    assert used == (expected,)


def test_division_is_cast_only_where_the_engine_truncates():
    cast = 'CAST("years" AS DOUBLE PRECISION) / "days"'
    assert cast in spell(adapt(ratio_plan(), POSTGRES, BUILT_IN_STRATEGIES)[0], POSTGRES)
    assert '"years" / "days"' in spell(adapt(ratio_plan(), DUCKDB, BUILT_IN_STRATEGIES)[0], DUCKDB)


# Names take the case the engine stores them in


def test_names_take_the_engine_case_but_output_names_do_not():
    upper = DUCKDB.extend("duckdb-upper", semantics={"identifier_case": "upper"})
    sql = compile_for("duckdb-upper", registry=STANDARD.add(dialects=[upper])).sql
    assert '"FACT_SALES"."ORDER_ID"' in sql and 'AS "order_count"' in sql


# Profiles are checked when they load


@pytest.mark.parametrize("text, mentions", [
    ('name = "x"\ninherits = "ansi"\n[capabilities]\nqualify = true\n', "unknown capability 'qualify'"),
    ('name = "x"\ninherits = "ansi"\n[capabilities]\ngrouping_sets = "9.5"\n', "set min_version"),
    ('name = "x"\ninherits = "ansi"\n[semantics]\nidentifier_case = "title"\n', "semantics.identifier_case"),
    ('name = "x"\ninherits = "ansi"\n[functions]\nmedian = "MEDIAN({0})"\n', "unknown function 'median'"),
    ('name = "x"\ninherits = "ansi"\n[functions]\nnullif = "NULLIF({0})"\n', "{0} to {1}"),
    ('name = "x"\ninherits = "ansi"\n[spelling]\nquote = "[]"\n', "one character"),
    ('name = "x"\ninherits = "ansi"\n[colours]\n', "unknown key 'colours'"),
    ('name = "x"\ninherits = "teradata"\n', "unknown dialect 'teradata'"),
    ('name = "X Y"\ninherits = "ansi"\n', "must be lower case"),
    ('name = "x"\n', "semantics.identifier_case must be"),  # a profile with no parent states everything
    ("name = [\n", "bad dialect profile"),
])
def test_bad_profiles_are_refused(tmp_path, text, mentions):
    path = tmp_path / "x.toml"
    path.write_text(text)
    with pytest.raises(ValueError, match=mentions.replace("[", r"\[").replace("{", r"\{").replace("}", r"\}")):
        load_dialect(path)


def test_registry_refuses_what_is_not_a_dialect():
    with pytest.raises(ExtensionConflict, match="is not a Dialect"):
        STANDARD.add(dialects=["mysql"])


def test_without_removes_capabilities_for_fallback_tests():
    plain = DUCKDB.without(NULLS_ORDERING)
    assert not plain.has(NULLS_ORDERING) and plain.has(GROUPING_SETS)
    assert plain.name == "duckdb-without-nulls_ordering"


def test_sort_keys_print_from_the_plan_alone():
    """The printer prints what the plan says: here a sort key that is never null."""
    sort = Sort(Aggregate(Scan("t"), (("k", Col("t", "k")),), ()), (SortKey("k", None),))
    plan = Compute(sort, (("k", Ref("k")),))
    assert spell(plan, ANSI).endswith('ORDER BY q."k"')
