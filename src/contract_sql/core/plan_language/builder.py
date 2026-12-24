"""The target of the lower step. Extensions add predicates, keys, measures and output
columns here; build() assembles them into blocks. The builder knows no extension names."""

from dataclasses import replace

from .blocks import Aggregate, And, Col, Compute, Filter, Join, Scan, Sort, conjoin, walk
from ..diagnostics import CompilerBug, InvalidContract


class PlanBuilder:
    TOTAL_FLAG = "_grp"

    def __init__(self, catalog):
        self.catalog = catalog
        self.fact: str | None = None
        self.where = []  # (condition, path)
        self.keys = []  # (alias, expression, path)
        self.measures = []  # (Measure, path)
        self.columns = []  # (alias, expression, path): the output, in order
        self.sort = []  # SortKey
        self.grand_total = False

    def build(self):
        self._check_names()
        if self.fact is None:
            raise CompilerBug("no extension chose a fact table")
        rel = Scan(self.fact)
        for edge in self._joins():
            rel = Join(rel, edge.table, Col(edge.from_table, edge.from_column), Col(edge.table, edge.to_column),
                       edge.cardinality)
        if self.where:
            conditions = tuple(c for c, _ in self.where)
            rel = Filter(rel, conditions[0] if len(conditions) == 1 else And(conditions))
        rel = Aggregate(rel, tuple((a, e) for a, e, _ in self.keys), tuple(m for m, _ in self.measures),
                        self.grand_total, self.TOTAL_FLAG)
        if self.sort:
            rel = Sort(rel, tuple(self.sort))
        return Compute(rel, tuple((a, e) for a, e, _ in self.columns))

    def _joins(self):
        """The join edges for every table the query touches, in first-use order, each once."""
        uses = [(e, p) for _, e, p in self.keys] + self.where
        uses += [(x, p) for m, p in self.measures for x in (m.arg, m.when) if x is not None]
        edges = []
        for expr, path in uses:
            for node in walk(expr):
                if isinstance(node, Col) and node.table != self.fact:
                    for edge in self.catalog.join_path(self.fact, node.table, path):
                        if edge not in edges:
                            edges.append(edge)
        return edges

    def _check_names(self):
        named = [(a, p) for a, _, p in self.keys] + [(m.alias, p) for m, p in self.measures]
        for names in (named, [(a, p) for a, _, p in self.columns]):
            seen = set()
            for alias, path in names:
                if alias == self.TOTAL_FLAG:
                    raise InvalidContract(f"output name '{alias}' is reserved", path)
                if alias in seen:
                    raise InvalidContract(f"duplicate output name '{alias}'", path, "use 'as' to rename a metric")
                seen.add(alias)


def fact_table(plan):
    """The table the plan scans."""
    while not isinstance(plan, Scan):
        plan = plan.input
    return plan.table


def restrict(plan, condition, edges):
    """The same plan with `condition` added to its WHERE, and any joins it needs."""
    if isinstance(plan, (Compute, Sort)):
        return replace(plan, input=restrict(plan.input, condition, edges))
    if not isinstance(plan, Aggregate):
        raise CompilerBug(f"cannot restrict a {type(plan).__name__}")
    source, where = plan.input, None
    if isinstance(source, Filter):
        source, where = source.input, source.condition
    joined, node = set(), source
    while isinstance(node, Join):
        joined.add(node.table)
        node = node.input
    for edge in edges:
        if edge.table not in joined:
            source = Join(source, edge.table, Col(edge.from_table, edge.from_column), Col(edge.table, edge.to_column),
                          edge.cardinality)
            joined.add(edge.table)
    return replace(plan, input=Filter(source, conjoin(where, condition)))
