# Planned extension: having. Not built, not loaded, not imported.
#
# What it answers: "Which regions made more than 300 in revenue?"
# The filter applies after the sums, not to the raw rows.
#
# Contract key:
#   "having": [ { "metric": "total_revenue", "op": ">", "value": 300 } ]
#
# Plan: a Filter placed above the Aggregate, on the measure's output column.
# The SQL becomes HAVING SUM(...) > 300, or a WHERE on the outer query.
#
# Checks:
#   METRIC_UNKNOWN when the metric is not one of the contract's metrics.
#
# Combinations to think about:
#   totals: a total row must not be dropped by the condition.
#   compare: say which period the condition applies to.
