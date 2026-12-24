# Planned extension: derived_metrics. Not built, not loaded, not imported.
#
# What it answers: "Average order value", which is revenue divided by orders.
#
# Contract key:
#   "derived": [ { "as": "avg_order_value", "expr": "total_revenue / order_count" } ]
#
# A better home may be the semantic model, not the contract. Then the AI only
# names "avg_order_value" and the formula is written once.
#
# Plan: a Compute block over the measures, with Arith and NullIfZero.
# Divide the totals, never average the per-row ratios.
#
# Checks:
#   METRIC_UNKNOWN for a name in the formula that is not a metric.
#   a formula that fails to parse, or names itself.
