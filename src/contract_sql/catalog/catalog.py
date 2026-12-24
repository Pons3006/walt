"""The catalog: what the compiler may know about a customer's data, and the name resolver.

A catalog adapter builds a Catalog from one model format. Lookups and join-path search
work the same whatever format the model came from.
"""

from dataclasses import dataclass

from ..core.diagnostics import AmbiguousJoin, NoJoinPath, UnknownDimension, UnknownMetric, suggest

# Only these are walked, so a join can never multiply fact rows.
SAFE_CARDINALITIES = ("many_to_one", "one_to_one")
CARDINALITIES = ("many_to_one", "one_to_one", "one_to_many", "many_to_many")


@dataclass(frozen=True)
class Metric:
    name: str
    agg: str
    column: str
    table: str
    kind: object  # MeasureKind


@dataclass(frozen=True)
class Dimension:
    name: str
    table: str
    column: str


@dataclass(frozen=True)
class Edge:
    """A walkable relationship: from_table.from_column = table.to_column."""

    table: str
    from_table: str
    from_column: str
    to_column: str
    cardinality: str


class Catalog:
    def __init__(self, datasets, metrics, dimensions, edges):
        self.datasets = tuple(datasets)
        self.metrics = {m.name: m for m in metrics}
        self.dimensions = {d.name: d for d in dimensions}
        self._edges = {}
        for edge in edges:
            self._edges.setdefault(edge.from_table, []).append(edge)

    def metric(self, name, path):
        if name not in self.metrics:
            raise UnknownMetric(f"unknown metric '{name}'", path, suggest(name, self.metrics))
        return self.metrics[name]

    def dimension(self, name, path):
        if name not in self.dimensions:
            raise UnknownDimension(f"unknown dimension '{name}'", path, suggest(name, self.dimensions))
        return self.dimensions[name]

    def join_path(self, start, target, path=None):
        """Shortest chain of grain-keeping edges from `start` to `target`, breadth first."""
        paths = {start: ()}
        ambiguous = set()
        frontier = [start]
        while frontier and target not in paths:
            reached = {}
            for node in frontier:
                for edge in self._edges.get(node, ()):
                    if edge.table in paths:
                        continue
                    if edge.table in reached or node in ambiguous:
                        ambiguous.add(edge.table)
                    if edge.table not in reached:
                        reached[edge.table] = paths[node] + (edge,)
            paths.update(reached)
            frontier = list(reached)
        if target not in paths:
            raise NoJoinPath(f"no many_to_one path from '{start}' to '{target}'", path,
                             "declare a relationship in the semantic model")
        if target in ambiguous:
            raise AmbiguousJoin(f"more than one shortest join path from '{start}' to '{target}'", path,
                                "the model needs a role, such as order date or ship date, to choose one")
        return paths[target]
