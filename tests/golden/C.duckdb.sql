SELECT
  CASE WHEN "_grp" = 1 THEN 'Total' ELSE "region" END AS "region",
  "order_count"
FROM (
  SELECT
    GROUPING(CAST("dim_store"."region" AS VARCHAR)) AS "_grp",
    CAST("dim_store"."region" AS VARCHAR) AS "region",
    COUNT(DISTINCT "fact_sales"."order_id") AS "order_count"
  FROM "fact_sales"
  LEFT JOIN "dim_store" ON "fact_sales"."store_id" = "dim_store"."store_id"
  GROUP BY GROUPING SETS ((CAST("dim_store"."region" AS VARCHAR)), ())
) AS q
ORDER BY q."_grp", q."region" NULLS LAST
