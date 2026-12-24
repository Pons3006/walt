SELECT
  CASE WHEN "_grp" = 1 THEN 'Total' ELSE "region" END AS "region",
  "total_revenue_2025",
  "total_revenue_2026",
  "total_revenue_2026" - "total_revenue_2025" AS "total_revenue_delta",
  (100.0 * ("total_revenue_2026" - "total_revenue_2025")) / NULLIF("total_revenue_2025", 0) AS "total_revenue_pct_change"
FROM (
  SELECT
    GROUPING(CAST("DIM_STORE"."REGION" AS VARCHAR)) AS "_grp",
    CAST("DIM_STORE"."REGION" AS VARCHAR) AS "region",
    SUM("FACT_SALES"."REVENUE") FILTER (WHERE CAST("DIM_CALENDAR"."FISCAL_YEAR" AS VARCHAR) = '2025') AS "total_revenue_2025",
    SUM("FACT_SALES"."REVENUE") FILTER (WHERE CAST("DIM_CALENDAR"."FISCAL_YEAR" AS VARCHAR) = '2026') AS "total_revenue_2026"
  FROM "FACT_SALES"
  LEFT JOIN "DIM_STORE" ON "FACT_SALES"."STORE_ID" = "DIM_STORE"."STORE_ID"
  LEFT JOIN "DIM_CALENDAR" ON "FACT_SALES"."ORDER_DATE" = "DIM_CALENDAR"."DATE"
  WHERE CAST("DIM_CALENDAR"."FISCAL_YEAR" AS VARCHAR) IN ('2025', '2026')
  GROUP BY GROUPING SETS ((CAST("DIM_STORE"."REGION" AS VARCHAR)), ())
) AS q
ORDER BY q."_grp", q."region" NULLS LAST
