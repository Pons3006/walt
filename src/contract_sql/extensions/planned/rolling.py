# Planned extension: rolling. Not built, not loaded, not imported.
#
# What it answers: "Revenue over the last three months, for each month."
# Also covers a running total for the year.
#
# Contract key:
#   "rolling": { "metric": "total_revenue", "window": 3, "kind": "sum" }
#
# Needs time_grain first, so there is a month column to roll over.
#
# Plan: a window function, SUM(x) OVER (ORDER BY month ROWS 2 PRECEDING).
# Uses the same new window block as rank and share_of_total.
#
# Checks:
#   a window that is not a positive whole number.
#   no time_grain in the contract.
#
# Missing months make a three-row window cover more than three months.
# Fill the gaps first, or roll over dates rather than rows.
