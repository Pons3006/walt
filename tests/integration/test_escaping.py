"""Values and names from the contract can never break out of their SQL literal or identifier."""

import pytest

REVENUE = {"metrics": [{"name": "total_revenue"}]}


@pytest.mark.parametrize("value", ["O'Brien", "x'; DROP TABLE fact_sales; --", 'say "hi"', "back\\slash", "new\nline"])
def test_filter_values_are_escaped(db, model, value):
    contract = {**REVENUE, "filters": [{"field": "region", "op": "=", "value": value}]}
    assert db.rows(db.compile(model, contract)) == [(None,)]
    assert db.rows("SELECT COUNT(*) FROM fact_sales") == [(9,)]


def test_aliases_are_quoted(db, model):
    contract = {"metrics": [{"name": "total_revenue", "as": 'rev "all" ; --'}]}
    assert db.query(db.compile(model, contract)) == (['rev "all" ; --'], [(1160.0,)])
