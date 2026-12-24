SELECT
  CASE WHEN "_grp" = 1 THEN 'Total' ELSE "region" END AS "region",
  "total_revenue_2025",
  "total_revenue_2026",
  "total_revenue_2026" - "total_revenue_2025" AS "total_revenue_delta",
  (100.0 * ("total_revenue_2026" - "total_revenue_2025")) / NULLIF("total_revenue_2025", 0) AS "total_revenue_pct_change"
FROM (
  SELECT
    0 AS "_grp",
    CAST("dim_store"."region" AS VARCHAR) AS "region",
    SUM(CASE WHEN CAST("dim_calendar"."fiscal_year" AS VARCHAR) = '2025' THEN "fact_sales"."revenue" END) AS "total_revenue_2025",
    SUM(CASE WHEN CAST("dim_calendar"."fiscal_year" AS VARCHAR) = '2026' THEN "fact_sales"."revenue" END) AS "total_revenue_2026"
  FROM "fact_sales"
  LEFT JOIN "dim_store" ON "fact_sales"."store_id" = "dim_store"."store_id"
  LEFT JOIN "dim_calendar" ON "fact_sales"."order_date" = "dim_calendar"."date"
  WHERE CAST("dim_calendar"."fiscal_year" AS VARCHAR) IN ('2025', '2026')
  GROUP BY CAST("dim_store"."region" AS VARCHAR)
  UNION ALL
  SELECT
    1 AS "_grp",
    CAST(NULL AS VARCHAR) AS "region",
    SUM(CASE WHEN CAST("dim_calendar"."fiscal_year" AS VARCHAR) = '2025' THEN "fact_sales"."revenue" END) AS "total_revenue_2025",
    SUM(CASE WHEN CAST("dim_calendar"."fiscal_year" AS VARCHAR) = '2026' THEN "fact_sales"."revenue" END) AS "total_revenue_2026"
  FROM "fact_sales"
  LEFT JOIN "dim_store" ON "fact_sales"."store_id" = "dim_store"."store_id"
  LEFT JOIN "dim_calendar" ON "fact_sales"."order_date" = "dim_calendar"."date"
  WHERE CAST("dim_calendar"."fiscal_year" AS VARCHAR) IN ('2025', '2026')
) AS q
ORDER BY q."_grp", CASE WHEN q."region" IS NULL THEN 1 ELSE 0 END, q."region"
