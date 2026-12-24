"""The protect, rewrite and read sockets: policies the form cannot remove, rewrite rules
that verify still checks, and upgraders for old form versions."""

from dataclasses import replace

import pytest

from contract_sql import Compiler, ExtensionConflict, PlanInvalid
from contract_sql.core.plan_language import Aggregate, Compute, Filter, Sort
from contract_sql.policies import Policy, RowFilter
from contract_sql.rewrites import RewriteRule
from contract_sql.upgraders import Upgrader
from helpers import COMPILER, STANDARD

NORTH_ONLY = RowFilter("north_only", "region", ("North",))
DIALECTS = [d for d in COMPILER.registry.dialects.values() if d.name not in STANDARD.dialects]


def compiler(**plugins):
    return Compiler(STANDARD.add(dialects=DIALECTS, **plugins))


class DropFilters(RewriteRule):
    """A broken rule: it removes the WHERE, and with it every policy."""

    name = "drop_filters"

    def apply(self, plan, query):
        if isinstance(plan, (Compute, Sort)):
            return replace(plan, input=self.apply(plan.input, query))
        if isinstance(plan, Aggregate) and isinstance(plan.input, Filter):
            return replace(plan, input=plan.input.input)
        return plan


def test_policy_restricts_rows_and_adds_its_join(db, model, contracts):
    protected = compiler(policies=(NORTH_ONLY,))
    # Contract A never touches dim_store, so the policy must add the join itself.
    result = protected.compile(model, contracts["A"], db.dialect)
    assert "dim_store" in result.sql.lower()  # some dialects upper-case names
    assert db.rows(result.sql) == [(120.0, 250.0)]
    assert result.lineage["policies"] == ["north_only"]


def test_the_form_cannot_widen_a_policy(db, model):
    contract = {"metrics": [{"name": "total_revenue"}], "group_by": ["region"],
                "filters": [{"field": "region", "op": "in", "value": ["North", "South", "West"]}]}
    sql = compiler(policies=(NORTH_ONLY,)).compile(model, contract, db.dialect).sql
    assert db.rows(sql) == [("North", 350.0)]


def test_policy_can_depend_on_who_asks(db, model):
    class OwnRegion(Policy):
        name = "own_region"

        def conditions(self, catalog, context):
            return RowFilter(self.name, "region", (context["region"],)).conditions(catalog, context)

    c = compiler(policies=(OwnRegion(),))
    revenue = {"metrics": [{"name": "total_revenue"}]}
    assert db.rows(c.compile(model, revenue, db.dialect, {"region": "West"}).sql) == [(240.0,)]
    assert db.rows(c.compile(model, revenue, db.dialect, {"region": "South"}).sql) == [(570.0,)]


def test_verify_refuses_a_rewrite_that_drops_a_policy(model, contracts):
    with pytest.raises(PlanInvalid, match="policy condition is missing"):
        compiler(policies=(NORTH_ONLY,), rewrite_rules=(DropFilters(),)).compile(model, contracts["A"], "duckdb")


def test_a_rewrite_that_changes_nothing_is_not_recorded(model, contracts):
    class Noop(RewriteRule):
        name = "noop"

    result = compiler(rewrite_rules=(Noop(),)).compile(model, contracts["B"], "duckdb")
    assert "noop" not in result.lineage["rewrites"]


def test_built_in_rewrites_are_recorded(model, contracts):
    rewrites = lambda name: compiler().compile(model, contracts[name], "duckdb").lineage["rewrites"]  # noqa: E731
    assert rewrites("A") == ["inner_join_when_filtered", "skip_plain_outer_select"]
    assert rewrites("B") == ["inner_join_when_filtered"]
    assert rewrites("C") == []


def test_a_plain_outer_select_is_skipped(model, contracts):
    a = compiler().compile(model, contracts["A"], "duckdb").sql
    assert a.count("SELECT") == 1 and "FROM (" not in a
    # C keeps its outer SELECT: it labels the total row and sorts.
    assert "FROM (" in compiler().compile(model, contracts["C"], "duckdb").sql


def test_upgraders_run_before_anything_reads_the_form(model):
    class RenameMeasures(Upgrader):
        """Version 0 forms called the field 'measures'."""

        name = "measures_to_metrics"

        def applies(self, contract):
            return "measures" in contract

        def upgrade(self, contract):
            new = dict(contract)
            new["metrics"] = new.pop("measures")
            return new

    old = {"measures": [{"name": "total_revenue"}]}
    current = {"metrics": [{"name": "total_revenue"}]}
    c = compiler(upgraders=(RenameMeasures(),))
    assert c.compile(model, old, "duckdb").sql == c.compile(model, current, "duckdb").sql
    assert old == {"measures": [{"name": "total_revenue"}]}


def test_plugins_need_unique_names():
    with pytest.raises(ExtensionConflict, match="policies"):
        STANDARD.add(policies=(NORTH_ONLY, NORTH_ONLY))
