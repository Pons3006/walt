"""The rewrite socket: rewrite rules, which the verify step checks again."""

import pytest

from contract_sql import Compiler, ExtensionConflict
from contract_sql.rewrites import RewriteRule
from helpers import COMPILER, STANDARD

DIALECTS = [d for d in COMPILER.registry.dialects.values() if d.name not in STANDARD.dialects]


def compiler(**plugins):
    return Compiler(STANDARD.add(dialects=DIALECTS, **plugins))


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


def test_rewrite_rules_need_unique_names():
    class Twice(RewriteRule):
        name = "twice"

    with pytest.raises(ExtensionConflict, match="rewrite rules"):
        STANDARD.add(rewrite_rules=(Twice(), Twice()))
