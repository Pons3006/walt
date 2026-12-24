"""The type and grain checker refuses plans that break a rule."""

import pytest

from contract_sql import PlanInvalid, compile_contract
from contract_sql.core.checker import verify
from contract_sql.core.plan_language import (Aggregate, Arith, AsText, Col, Compute, Join, Measure, Ref, Scan, Sort,
                                             SortKey)

SALES = Scan("fact_sales")
STORES = Join(SALES, "dim_store", Col("fact_sales", "store_id"), Col("dim_store", "store_id"), "many_to_one")
REVENUE_SUM = Measure("rev", "sum", Col("fact_sales", "revenue"))


@pytest.mark.parametrize("plan, mentions", [
    (Aggregate(Join(SALES, "fact_returns", Col("fact_sales", "order_id"), Col("fact_returns", "order_id"),
                    "one_to_many"), (), (REVENUE_SUM,)), "change the grain"),
    (Aggregate(SALES, (("region", Col("dim_store", "region")),), (REVENUE_SUM,)), "not joined"),
    (Compute(Aggregate(SALES, (), (REVENUE_SUM,)), (("x", Ref("missing")),)), "missing"),
    (Compute(Aggregate(STORES, (("region", AsText(Col("dim_store", "region"))),), (REVENUE_SUM,)),
             (("bad", Arith("-", Ref("region"), Ref("rev"))),)), "arithmetic on a text"),
    (Sort(Aggregate(SALES, (), (REVENUE_SUM,)), (SortKey("region"),)), "sort key 'region'"),
    (Aggregate(SALES, (), (Measure("m", "median", Col("fact_sales", "revenue")),)), "median"),
    (Aggregate(SALES, (), (REVENUE_SUM,), grand_total=True), "grand total needs"),
])
def test_verify_refuses_broken_plans(plan, mentions):
    with pytest.raises(PlanInvalid, match=mentions):
        verify(plan)


def test_verify_reports_grain_and_types(model, contracts):
    schema = verify(compile_contract(model, contracts["B"], "duckdb").plan)
    assert schema.grain == ("region",)
    assert schema.columns == {"region": "text", "total_revenue_2025": "number", "total_revenue_2026": "number",
                              "total_revenue_delta": "number", "total_revenue_pct_change": "number"}


