# Planned extension: rank. Not built, not loaded, not imported.
#
# What it answers: "Rank stores by revenue within each region."
#
# Contract key:
#   "rank": { "by": "total_revenue", "within": "region", "direction": "desc" }
#
# Plan: a window function, RANK() OVER (PARTITION BY ... ORDER BY ...).
# Uses the same new window block as share_of_total.
#
# Checks:
#   "within" must be one of the group_by columns.
#   METRIC_UNKNOWN when "by" is not a metric in the contract.
#
# Ties: RANK gives 1, 1, 3, while DENSE_RANK gives 1, 1, 2. Let the contract choose.
