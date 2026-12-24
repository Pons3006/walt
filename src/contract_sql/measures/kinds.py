"""Measure kinds: how each kind of number combines into a total.

Totals and any future subtotal, rollup or summary-table rewrite ask the metric's kind
instead of hard-coding the rule. A new kind of number is one new MeasureKind,
registered like any other plug-in.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class MeasureKind:
    name: str
    aggregations: tuple  # aggregations a metric of this kind may use
    combine: str  # "add": parts may be summed. "recompute": must be recounted from base rows.


ADDITIVE = MeasureKind("additive", ("sum",), "add")
DISTINCT_COUNT = MeasureKind("distinct_count", ("count_distinct",), "recompute")

