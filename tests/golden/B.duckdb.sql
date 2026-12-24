SELECT
  CASE WHEN "_grp" = 1 THEN 'Total' ELSE "region" END AS "region",
  "total_revenue_2025",
  "total_revenue_2026",
  "total_revenue_2026" - "total_revenue_2025" AS "total_revenue_delta",
  (100.0 * ("total_revenue_2026" - "total_revenue_2025")) / NULLIF("total_revenue_2025", 0) AS "total_revenue_pct_change"
FROM (
  SELECT
    GROUPING(CAST("dim_store"."region" AS VARCHAR)) AS "_grp",
    CAST("dim_store"."region" AS VARCHAR) AS "region",
    SUM("fact_sales"."revenue") FILTER (WHERE CAST("dim_calendar"."fiscal_year" AS VARCHAR) = '2025') AS "total_revenue_2025",
    SUM("fact_sales"."revenue") FILTER (WHERE CAST("dim_calendar"."fiscal_year" AS VARCHAR) = '2026') AS "total_revenue_2026"
  FROM "fact_sales"
  LEFT JOIN "dim_store" ON "fact_sales"."store_id" = "dim_store"."store_id"
  LEFT JOIN "dim_calendar" ON "fact_sales"."order_date" = "dim_calendar"."date"
  WHERE CAST("dim_calendar"."fiscal_year" AS VARCHAR) IN ('2025', '2026')
  GROUP BY GROUPING SETS ((CAST("dim_store"."region" AS VARCHAR)), ())
) AS q
ORDER BY q."_grp", q."region" NULLS LAST
