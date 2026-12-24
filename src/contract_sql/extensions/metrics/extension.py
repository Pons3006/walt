"""Extension: `metrics`, with aliases and per-metric filters.

A per-metric filter becomes a conditional aggregate, so two readings of the same metric
come from one scan: SUM(revenue) FILTER (WHERE channel = 'Online') next to SUM(revenue).
"""

from dataclasses import dataclass

from ...core.diagnostics import UnsupportedFeature
from ...core.plan_language import Col, Measure, Ref, conjoin
from ..base import Extension
from ..filters.extension import read_filters, resolve_filters


@dataclass(frozen=True)
class MetricSpec:
    metric: object  # str after read, Metric after resolve
    alias: str
    filters: tuple
    path: str


class Metrics(Extension):
    def read(self, raw, path):
        return tuple(MetricSpec(m["name"], m.get("as", m["name"]), read_filters(m.get("filters"), f"{path}[{i}].filters"),
                                f"{path}[{i}]") for i, m in enumerate(raw))

    def resolve(self, spec, catalog, path):
        return tuple(MetricSpec(catalog.metric(s.metric, f"{s.path}.name"), s.alias,
                                resolve_filters(s.filters, catalog), s.path) for s in spec)

    def check(self, query):
        facts = sorted({s.metric.table for s in query.specs[self.key]})
        if len(facts) > 1:
            raise UnsupportedFeature(f"metrics come from more than one fact table: {', '.join(facts)}", self.key,
                                     "query each fact table separately for now")

    def lower(self, spec, query, builder):
        builder.fact = spec[0].metric.table
        for s in spec:
            m = s.metric
            when = conjoin(*(condition for condition, _ in s.filters))
            builder.measures.append((Measure(s.alias, m.agg, Col(m.table, m.column), when), s.path))
            builder.columns.append((s.alias, Ref(s.alias), s.path))


EXTENSION = Metrics
