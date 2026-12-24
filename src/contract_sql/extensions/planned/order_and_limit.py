# Planned extension: order_and_limit. Not built, not loaded, not imported.
#
# What it answers: "The top 5 stores by revenue."
#
# Contract key:
#   "order_by": [ { "field": "total_revenue", "direction": "desc" } ],
#   "limit": 5
#
# Plan: the existing Sort block, with new keys, plus a new Limit block.
# Limit is spelled LIMIT in most databases and FETCH FIRST in some.
# That difference belongs in the dialect profiles, as a new construct.
#
# Checks:
#   a limit that is not a positive whole number.
#   a sort field that is not in the output.
#
# Combinations to think about:
#   totals: the total row should cover all rows, not only the top 5.
#   ties at the cut: add a second sort key so the output stays the same on every run.
