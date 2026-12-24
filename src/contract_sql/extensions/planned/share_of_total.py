# Planned extension: share_of_total. Not built, not loaded, not imported.
#
# What it answers: "What percent of revenue came from each region?"
#
# Contract key:
#   "share_of_total": [ "total_revenue" ]
#
# Plan: each group's value divided by the sum over all groups.
# Needs a window sum, SUM(x) OVER (), which is a new plan block.
# A database without windows can join to a one-row total instead,
# as a fallback strategy in the dialect layer.
#
# Checks:
#   METRIC_UNKNOWN when the metric is not in the contract.
#
# Combinations to think about:
#   filters: the share is of the filtered total, not of all data.
#   totals: the total row shows 100%.
