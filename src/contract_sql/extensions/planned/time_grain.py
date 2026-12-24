# Planned extension: time_grain. Not built, not loaded, not imported.
#
# What it answers: "Revenue per month in 2026", which is a monthly trend.
#
# Contract key:
#   "time_grain": { "field": "date", "grain": "month" }
#
# Plan: a group column made with Func("date_trunc_month", ...), which the
# function catalog already holds. Each dialect profile spells it its own way.
# Rows sort by the month, oldest first.
#
# Checks:
#   DIMENSION_UNKNOWN when the field is not a date.
#   DIALECT_UNSUPPORTED when the database has no spelling for the grain.
#
# Later grains: day, week, quarter, year. Each one is a new catalog function.
# Months with no sales: show them as 0 or leave them out. Decide before building.
