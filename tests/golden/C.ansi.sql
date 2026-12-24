SELECT
  CASE WHEN "_grp" = 1 THEN 'Total' ELSE "region" END AS "region",
  "order_count"
FROM (
  SELECT
    0 AS "_grp",
    CAST("dim_store"."region" AS VARCHAR) AS "region",
    COUNT(DISTINCT "fact_sales"."order_id") AS "order_count"
  FROM "fact_sales"
  LEFT JOIN "dim_store" ON "fact_sales"."store_id" = "dim_store"."store_id"
  GROUP BY CAST("dim_store"."region" AS VARCHAR)
  UNION ALL
  SELECT
    1 AS "_grp",
    CAST(NULL AS VARCHAR) AS "region",
    COUNT(DISTINCT "fact_sales"."order_id") AS "order_count"
  FROM "fact_sales"
  LEFT JOIN "dim_store" ON "fact_sales"."store_id" = "dim_store"."store_id"
) AS q
ORDER BY q."_grp", CASE WHEN q."region" IS NULL THEN 1 ELSE 0 END, q."region"
