"""Extension: `totals`, a grand total row.

Lowering: the aggregate gets a grand-total row recomputed from the base rows, so a
distinct count's total is recounted (8 orders, not 4 + 3 + 2 = 9). Group labels become
text, the first one shows the `label` option on that row, and the row sorts at `position`.
"""

from ...core.diagnostics import InvalidContract, UnsupportedFeature
from ...core.plan_language import AsText, Cmp, IfElse, Lit, Ref, SortKey
from ..base import Extension

# How the lowering forms a total for each measure kind's combine rule.
SUPPORTED_COMBINE = ("add", "recompute")  # both are correct when every total is recomputed


class Totals(Extension):
    def check_options(self):
        if self.options["position"] not in ("first", "last"):
            raise ValueError("position must be 'first' or 'last'")

    def check(self, query):
        if not query.specs[self.key]:
            return
        if not query.specs.get("group_by"):
            raise InvalidContract("a grand total needs a group_by", self.key,
                                  "an ungrouped query is already the total")
        for s in query.specs.get("metrics", ()):
            if s.metric.kind.combine not in SUPPORTED_COMBINE:
                raise UnsupportedFeature(f"no total rule for measure kind '{s.metric.kind.name}'", s.path)

    def lower(self, spec, query, builder):
        if not spec:
            return
        builder.grand_total = True
        builder.keys = [(alias, expr if isinstance(expr, AsText) else AsText(expr), path)
                        for alias, expr, path in builder.keys]
        first = builder.keys[0][0]
        is_total = Cmp("=", Ref(builder.TOTAL_FLAG), (Lit(1),))
        label = Lit(self.options["label"])
        builder.columns = [(a, IfElse(is_total, label, e) if a == first else e, p) for a, e, p in builder.columns]
        builder.sort.insert(0, SortKey(builder.TOTAL_FLAG, nulls=None, descending=self.options["position"] == "first"))


EXTENSION = Totals
