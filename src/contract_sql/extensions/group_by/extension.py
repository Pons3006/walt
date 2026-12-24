"""Extension: `group_by`, one output row per combination of dimension values."""

from ...core.plan_language import Col, Ref, SortKey
from ..base import Extension


class GroupBy(Extension):
    def check_options(self):
        if self.options["nulls"] not in ("first", "last"):
            raise ValueError("nulls must be 'first' or 'last'")

    def read(self, raw, path):
        return tuple((name, f"{path}[{i}]") for i, name in enumerate(raw or ()))

    def resolve(self, spec, catalog, path):
        return tuple((catalog.dimension(name, at), at) for name, at in spec)

    def lower(self, spec, query, builder):
        for dim, path in spec:
            builder.keys.append((dim.name, Col(dim.table, dim.column), path))
            builder.columns.append((dim.name, Ref(dim.name), path))
            builder.sort.append(SortKey(dim.name, nulls=self.options["nulls"]))


EXTENSION = GroupBy
