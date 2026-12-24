"""Extension: `filters`, conditions on dimensions that restrict the rows of the whole query.

The manifest's schema checks each filter's shape. The helpers here are shared with
per-metric filters in the metrics extension.
"""

from dataclasses import dataclass

from ...core.diagnostics import InvalidContract
from ...core.plan_language import Cmp, Col, Lit
from ..base import Extension

SQL_OPERATOR = {"!=": "<>"}  # every other operator is spelled as written


@dataclass(frozen=True)
class FilterSpec:
    field: str
    op: str
    values: tuple
    model: object
    path: str


def read_filters(raw, path):
    specs = []
    for i, f in enumerate(raw or ()):
        at = f"{path}[{i}]"
        op, value = f["op"], f["value"]
        if op == "in" and not (isinstance(value, list) and value):
            raise InvalidContract("'in' needs a non-empty list", f"{at}.value")
        if op != "in" and isinstance(value, list):
            raise InvalidContract(f"'{op}' needs a single value", f"{at}.value", "use 'in' for a list")
        values = tuple(value) if op == "in" else (value,)
        specs.append(FilterSpec(f["field"], SQL_OPERATOR[op] if op in SQL_OPERATOR else op, values, f.get("model"), at))
    return tuple(specs)


def resolve_filters(specs, catalog):
    """[(condition, path)] for each filter."""
    resolved = []
    for s in specs:
        dim = catalog.dimension(s.field, f"{s.path}.field")
        if s.model is not None and s.model != dim.table:
            raise InvalidContract(f"'{dim.name}' lives on '{dim.table}', not '{s.model}'", f"{s.path}.model")
        resolved.append((Cmp(s.op, Col(dim.table, dim.column), tuple(Lit(v) for v in s.values)), s.path))
    return tuple(resolved)


class Filters(Extension):
    def read(self, raw, path):
        return read_filters(raw, path)

    def resolve(self, spec, catalog, path):
        return resolve_filters(spec, catalog)

    def lower(self, spec, query, builder):
        # Dimension filters go in WHERE, not in the join, so they really restrict.
        builder.where.extend(spec)


EXTENSION = Filters
