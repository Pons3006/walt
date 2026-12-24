"""Every extension's examples, and further contract shapes, executed on every database
and every dialect spelling."""

import copy

import pytest

from contract_sql import testing
from helpers import CASES, COMPILER, STANDARD, TESTS


def assert_rows(actual, expected):
    assert len(actual) == len(expected)
    for got, want in zip(actual, expected):
        assert len(got) == len(want)
        for g, w in zip(got, want):
            if isinstance(w, (int, float)) and g is not None:
                assert float(g) == pytest.approx(w, abs=0.01)
            else:
                assert g == w


@pytest.mark.parametrize("case", CASES, ids=[f"{c.extension}-{c.name}" for c in CASES])
def test_extension_examples(db, model, case):
    columns, rows = db.query(db.compile(model, case.contract))
    assert columns == case.expected["columns"]
    assert testing.same_rows(rows, case.expected["rows"])


def test_conformance_kit_passes_on_every_target(db, model):
    assert testing.check(COMPILER.registry, db.dialect, db.query, model, CASES) == []


def test_every_extension_has_sample_contracts():
    folders = {p.name for p in (TESTS / "contracts").iterdir() if p.is_dir()}
    assert folders == {e.key for e in STANDARD.extensions}
    assert {c.extension for c in CASES} == folders


def test_contract_c_distinct_total_is_recounted_not_summed(db, model, contracts):
    rows = db.rows(db.compile(model, contracts["C"]))
    assert rows[-1] == ("Total", 8)
    assert sum(count for _, count in rows[:-1]) == 9


@pytest.mark.parametrize("name", ["B", "C"])
def test_totals_row_equals_the_ungrouped_query(db, model, contracts, name):
    grouped = db.rows(db.compile(model, contracts[name]))
    ungrouped = copy.deepcopy(contracts[name])
    ungrouped.pop("group_by")
    ungrouped.pop("totals")
    (whole,) = db.rows(db.compile(model, ungrouped))
    assert grouped[-1][0] == "Total"
    assert_rows([grouped[-1][1:]], [whole])


def test_compare_outputs_subset_and_primary_order(db, model, contracts):
    contract = copy.deepcopy(contracts["B"])
    contract["compare"].update(primary="2025", outputs=["delta"])
    assert_rows(db.rows(db.compile(model, contract)),
                [("North", -150), ("South", -170), ("West", 60), ("Total", -260)])


def test_compare_with_metric_filter_and_distinct_count(db, model):
    contract = {
        "metrics": [{"name": "order_count", "as": "online_orders",
                     "filters": [{"field": "channel", "op": "=", "value": "Online"}]}],
        "group_by": ["region"],
        "compare": {"dimension": "fiscal_year", "periods": ["2025", "2026"], "primary": "2026",
                    "outputs": ["values", "pct_change"]},
    }
    columns, rows = db.query(db.compile(model, contract))
    assert columns == ["region", "online_orders_2025", "online_orders_2026", "online_orders_pct_change"]
    # A zero base gives NULL, not a division error. Integer counts still divide as decimals.
    assert_rows(rows, [("North", 1, 1, 0.0), ("South", 0, 1, None), ("West", 1, 0, -100.0)])


def test_two_group_columns_with_total(db, model):
    contract = {"metrics": [{"name": "total_revenue"}], "group_by": ["region", "channel"], "totals": "grand"}
    rows = db.rows(db.compile(model, contract))
    assert rows[-1] == ("Total", None, 1160.0)
    assert len(rows) == 7  # 3 regions x 2 channels, plus the total


def test_in_and_comparison_filters(db, model):
    contract = {
        "metrics": [{"name": "total_revenue"}],
        "group_by": ["channel"],
        "filters": [{"field": "region", "op": "in", "value": ["North", "West"]},
                    {"field": "fiscal_year", "op": ">=", "value": 2026}],
    }
    assert db.rows(db.compile(model, contract)) == [("Online", 120.0), ("Retail", 220.0)]
