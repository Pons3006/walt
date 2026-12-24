"""A dimension never drops facts, and a dimension filter really restricts."""

from contract_sql import generate_sql

ORPHAN = "INSERT INTO fact_sales VALUES ('O-900','2026-06-20','2026-06-22','S9','Online',1000)"
NO_CALENDAR = "INSERT INTO fact_sales VALUES ('O-901','2027-01-01','2027-01-02','S1','Retail',7)"


def revenue(**contract):
    return {"metrics": [{"name": "total_revenue"}], **contract}


def test_sale_with_missing_store_still_counts(db, model):
    db.execute(ORPHAN)
    year = [{"field": "fiscal_year", "op": "=", "value": 2026}]
    # The query joins dim_store only because a per-metric filter needs it.
    contract = {
        "metrics": [{"name": "total_revenue"},
                    {"name": "total_revenue", "as": "north",
                     "filters": [{"field": "region", "op": "=", "value": "North"}]}],
        "filters": year,
    }
    assert db.rows(db.compile(model, contract)) == [(1710.0, 250.0)]


def test_sale_with_missing_store_groups_under_null(db, model):
    db.execute(ORPHAN)
    rows = db.rows(db.compile(model, revenue(group_by=["region"], totals="grand")))
    assert rows == [("North", 350.0), ("South", 570.0), ("West", 240.0), (None, 1000.0), ("Total", 2160.0)]


def test_dimension_filter_restricts(db, model):
    db.execute(ORPHAN)
    north = [{"field": "region", "op": "=", "value": "North"}]
    assert db.rows(db.compile(model, revenue(filters=north))) == [(350.0,)]
    not_north = [{"field": "region", "op": "!=", "value": "North"}]
    assert db.rows(db.compile(model, revenue(filters=not_north))) == [(810.0,)]


def test_sale_with_missing_date_still_counts(db, model):
    db.execute(NO_CALENDAR)
    assert db.rows(db.compile(model, revenue(group_by=["fiscal_year"]))) == [(2025, 450.0), (2026, 710.0), (None, 7.0)]


def test_only_needed_tables_are_joined(model, contracts):
    sql_c = generate_sql(model, contracts["C"], "duckdb")
    assert "dim_store" in sql_c and "dim_calendar" not in sql_c
    sql = generate_sql(model, revenue(group_by=["channel"]), "duckdb")
    assert "JOIN" not in sql


def joins(sql):
    return [line.strip().split(" ON ")[0] for line in sql.splitlines() if "JOIN" in line]


def test_a_join_is_left_unless_the_where_needs_its_table(model, contracts):
    # A and B filter on the year in WHERE, so a sale with no date is dropped anyway.
    assert joins(generate_sql(model, contracts["A"], "duckdb")) == ['JOIN "dim_calendar"']
    assert joins(generate_sql(model, contracts["B"], "duckdb")) == ['LEFT JOIN "dim_store"', 'JOIN "dim_calendar"']
    assert joins(generate_sql(model, contracts["C"], "duckdb")) == ['LEFT JOIN "dim_store"']


def test_a_per_metric_filter_keeps_the_left_join(model):
    # A per-metric filter counts only some rows. It must not drop the others.
    contract = {"metrics": [{"name": "total_revenue"},
                            {"name": "total_revenue", "as": "north",
                             "filters": [{"field": "region", "op": "=", "value": "North"}]}]}
    assert joins(generate_sql(model, contract, "duckdb")) == ['LEFT JOIN "dim_store"']
