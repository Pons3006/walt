"""Every refusal is a named error with a stable code, the place on the form, and a hint."""

import copy

import pytest

from contract_sql import (AmbiguousJoin, ContractError, DialectUnsupported, InvalidContract, InvalidModel, NoJoinPath, UnknownDialect,
                          UnknownDimension, UnknownMetric, UnsupportedFeature, generate_sql)

REVENUE = {"metrics": [{"name": "total_revenue"}]}
B = {
    "metrics": [{"name": "total_revenue"}],
    "group_by": ["region"],
    "compare": {"dimension": "fiscal_year", "periods": ["2025", "2026"], "primary": "2026"},
}


def with_compare(**changes):
    contract = copy.deepcopy(B)
    contract["compare"].update(changes)
    return contract


# (contract, error class, path on the form, text the message must contain)
CONTRACT_REFUSALS = [
    ({"metrics": [{"name": "total_revnue"}]}, UnknownMetric, "metrics[0].name", "did you mean 'total_revenue'"),
    ({"metrics": [{"name": "profit"}]}, UnknownMetric, "metrics[0].name", "known: total_revenue, order_count"),
    ({**REVENUE, "group_by": ["regoin"]}, UnknownDimension, "group_by[0]", "did you mean 'region'"),
    ({**REVENUE, "filters": [{"field": "country", "op": "=", "value": "IN"}]}, UnknownDimension,
     "filters[0].field", "country"),
    ({**REVENUE, "having": [{"field": "total_revenue", "op": ">", "value": 1}]}, UnsupportedFeature, "having",
     "'having' is not supported"),
    ({**REVENUE, "order_by": ["total_revenue"]}, UnsupportedFeature, "order_by", "order_by"),
    ({"metrics": [{"name": "total_revenue", "window": "7d"}]}, UnsupportedFeature, "metrics[0].window", "window"),
    ({**REVENUE, "filters": [{"field": "region", "op": "like", "value": "N%"}]}, UnsupportedFeature,
     "filters[0].op", "like"),
    ({**REVENUE, "group_by": ["region"], "totals": "subtotals"}, UnsupportedFeature, "totals", "only 'grand'"),
    (with_compare(periods=["2024", "2025", "2026"]), InvalidContract, "compare.base", "name the base period"),
    (with_compare(periods=["2025", "2026"], base="2023"), InvalidContract, "compare.base", "another of the periods"),
    (with_compare(periods=["2026"]), InvalidContract, "compare.periods", "at least 2"),
    (with_compare(periods=["2026", 2026]), InvalidContract, "compare.periods", "must differ"),
    (with_compare(outputs=["values", "ratio"]), UnsupportedFeature, "compare.outputs[1]", "ratio"),
    (with_compare(primary="2027"), InvalidContract, "compare.primary", "use '2025' or '2026'"),
    (with_compare(periods=["2026", "2026"]), InvalidContract, "compare.periods", "must not repeat"),
    (with_compare(dimension="region"), InvalidContract, "compare.dimension", "remove it from group_by"),
    (with_compare(dimension="week"), UnknownDimension, "compare.dimension", "week"),
    ({"metrics": [{"name": "total_revenue"}, {"name": "total_revenue"}]}, InvalidContract, "metrics[1]",
     "use 'as'"),
    ({"metrics": [{"name": "total_revenue", "as": "region"}], "group_by": ["region"]}, InvalidContract,
     "metrics[0]", "duplicate output name 'region'"),
    ({"metrics": [{"name": "total_revenue", "as": "_grp"}]}, InvalidContract, "metrics[0]", "reserved"),
    ({**REVENUE, "totals": "grand"}, InvalidContract, "totals", "needs a group_by"),
    ({"metrics": []}, InvalidContract, "metrics", "non-empty"),
    ({"metrics": "total_revenue"}, InvalidContract, "metrics", "list"),
    ({"group_by": ["region"]}, InvalidContract, "metrics", "is required"),
    ({**REVENUE, "group_by": "region"}, InvalidContract, "group_by", "list"),
    ({**REVENUE, "filters": [{"field": "region", "op": "="}]}, InvalidContract, "filters[0]", "'value'"),
    ({**REVENUE, "filters": [{"field": "region", "op": "in", "value": []}]}, InvalidContract, "filters[0].value",
     "'in'"),
    ({**REVENUE, "filters": [{"field": "region", "op": "=", "value": None}]}, InvalidContract, "filters[0].value",
     "must be a string, number, boolean or list"),
    ({**REVENUE, "filters": [{"field": "region", "op": "=", "value": ["North"]}]}, InvalidContract,
     "filters[0].value", "use 'in'"),
    ({**REVENUE, "filters": [{"field": "region", "op": "in", "value": [{"x": 1}]}]}, InvalidContract,
     "filters[0].value[0]", "string, number or boolean"),
    ({"metrics": [{"name": 7}]}, InvalidContract, "metrics[0].name", "must be a string"),
    ({"metrics": [{"name": "total_revenue", "as": ""}]}, InvalidContract, "metrics[0].as", "must not be empty"),
    ({"metrics": [{"as": "x"}]}, InvalidContract, "metrics[0]", "missing 'name'"),
    ({**REVENUE, "group_by": "region", "totals": True}, InvalidContract, "group_by", "list"),
    ({**REVENUE, "filters": [{"field": "region", "op": True, "value": 1}]}, UnsupportedFeature, "filters[0].op",
     "'True' is not supported"),
    ({**REVENUE, "filters": [{"field": "fiscal_year", "op": "=", "value": float("nan")}]}, InvalidContract,
     "filters[0].value", "finite"),
    ({**REVENUE, "filters": [{"field": "region", "op": "=", "value": "North", "model": "fact_sales"}]},
     InvalidContract, "filters[0].model", "lives on 'dim_store'"),
    ("not a contract", InvalidContract, "contract", "object"),
]


@pytest.mark.parametrize("contract, error, path, mentions", CONTRACT_REFUSALS)
def test_contract_refusals(model, contract, error, path, mentions):
    with pytest.raises(error) as caught:
        generate_sql(model, contract, "duckdb")
    assert isinstance(caught.value, ContractError)
    assert caught.value.path == path
    assert mentions in str(caught.value)
    assert str(caught.value).startswith(f"[{error.code}] at {path}: ")


def test_error_codes_are_unique():
    classes = [InvalidModel, InvalidContract, UnknownMetric, UnknownDimension, UnsupportedFeature, NoJoinPath,
               AmbiguousJoin, UnknownDialect, DialectUnsupported]
    assert len({c.code for c in classes}) == len(classes)


def test_unknown_dialect(model):
    with pytest.raises(UnknownDialect, match="snowflake"):
        generate_sql(model, REVENUE, "snowflake")


def test_two_paths_to_one_table_is_ambiguous(model):
    # Order date and ship date both lead to dim_calendar: the compiler must not guess.
    model["relationships"].append({"from": "fact_sales", "from_column": "ship_date", "to": "dim_calendar",
                                   "to_column": "date", "cardinality": "many_to_one"})
    with pytest.raises(AmbiguousJoin, match="dim_calendar") as caught:
        generate_sql(model, {**REVENUE, "group_by": ["fiscal_year"]}, "duckdb")
    assert caught.value.path == "group_by[0]"
    # Queries that never touch dim_calendar are unaffected.
    generate_sql(model, {**REVENUE, "group_by": ["region"]}, "duckdb")


def test_unrelated_table_has_no_join_path(model):
    model["datasets"].append({"name": "dim_promo"})
    model["dimensions"].append({"name": "promo", "model": "dim_promo"})
    with pytest.raises(NoJoinPath, match="dim_promo") as caught:
        generate_sql(model, {**REVENUE, "filters": [{"field": "promo", "op": "=", "value": "x"}]}, "duckdb")
    assert caught.value.path == "filters[0]"


def test_one_to_many_is_never_followed(model):
    # Counting stores by channel would walk dim_store -> fact_sales and multiply store rows.
    model["metrics"].append({"name": "store_count", "agg": "count_distinct", "expression": "store_id",
                             "model": "dim_store"})
    with pytest.raises(NoJoinPath, match="fact_sales"):
        generate_sql(model, {"metrics": [{"name": "store_count"}], "group_by": ["channel"]}, "duckdb")


def test_declared_one_to_many_relationship_is_not_walked(model):
    # A fact-to-returns relationship exists, but following it would repeat each sale per return.
    model["datasets"].append({"name": "fact_returns"})
    model["relationships"].append({"from": "fact_sales", "from_column": "order_id", "to": "fact_returns",
                                   "to_column": "order_id", "cardinality": "one_to_many"})
    model["dimensions"].append({"name": "return_reason", "model": "fact_returns"})
    with pytest.raises(NoJoinPath, match="fact_returns"):
        generate_sql(model, {**REVENUE, "group_by": ["return_reason"]}, "duckdb")


def test_metrics_from_two_fact_tables(model):
    model["datasets"].append({"name": "fact_returns"})
    model["metrics"].append({"name": "refunds", "agg": "sum", "expression": "amount", "model": "fact_returns"})
    with pytest.raises(UnsupportedFeature, match="fact_returns"):
        generate_sql(model, {"metrics": [{"name": "total_revenue"}, {"name": "refunds"}]}, "duckdb")


@pytest.mark.parametrize("change, error, path, mentions", [
    (lambda m: m.pop("metrics"), InvalidModel, "model", "'metrics' must be a list"),
    (lambda m: m["metrics"][0].update(model="fact_orders"), InvalidModel, "model.metrics[0]", "fact_orders"),
    (lambda m: m["dimensions"][0].update(model="dim_region"), InvalidModel, "model.dimensions[0]", "dim_region"),
    (lambda m: m["relationships"][0].update(to="dim_shop"), InvalidModel, "model.relationships[0]", "dim_shop"),
    (lambda m: m["relationships"][0].update(cardinality="many_to_won"), InvalidModel, "model.relationships[0]",
     "did you mean 'many_to_one'"),
    (lambda m: m["datasets"].append({"name": "dim_store"}), InvalidModel, "model.datasets[3]", "duplicate"),
    (lambda m: m["metrics"][0].update(agg="median"), UnsupportedFeature, "model.metrics[0]", "median"),
    (lambda m: m["metrics"][0].update(measure_class="ratio"), UnsupportedFeature, "model.metrics[0]", "ratio"),
    (lambda m: m["metrics"][0].update(expression="revenue * 2"), UnsupportedFeature, "model.metrics[0]", "revenue"),
])
def test_model_refusals(model, change, error, path, mentions):
    change(model)
    with pytest.raises(error) as caught:
        generate_sql(model, REVENUE, "duckdb")
    assert caught.value.path == path
    assert mentions in str(caught.value)


def test_measure_class_is_optional(model):
    for m in model["metrics"]:
        m.pop("measure_class")
    generate_sql(model, REVENUE, "duckdb")
