"""Catalog adapter for the brief's semantic-model JSON: datasets, relationships, metrics,
dimensions. Another model format would be another adapter that builds the same Catalog."""

from ..core.diagnostics import InvalidModel, UnsupportedFeature, suggest
from .catalog import CARDINALITIES, SAFE_CARDINALITIES, Catalog, Dimension, Edge, Metric


def load(raw, measure_kinds):
    datasets = []
    for i, d in enumerate(_field(raw, "datasets", list, "model")):
        name = _field(d, "name", str, f"model.datasets[{i}]")
        if name in datasets:
            raise InvalidModel(f"duplicate dataset name '{name}'", f"model.datasets[{i}]")
        datasets.append(name)

    def dataset(entry, key, path):
        name = _field(entry, key, str, path)
        if name not in datasets:
            raise InvalidModel(f"unknown dataset '{name}'", path, suggest(name, datasets))
        return name

    kinds = {k.name: k for k in measure_kinds}
    metrics = []
    for i, m in enumerate(_field(raw, "metrics", list, "model")):
        path = f"model.metrics[{i}]"
        name = _field(m, "name", str, path)
        agg = _field(m, "agg", str, path)
        kind_name = m.get("measure_class") or _only_kind(agg, measure_kinds, path)
        if kind_name not in kinds:
            raise UnsupportedFeature(f"metric '{name}' has measure kind '{kind_name}', which is not supported",
                                     path, suggest(kind_name, kinds))
        if agg not in kinds[kind_name].aggregations:
            raise UnsupportedFeature(f"metric '{name}': aggregation '{agg}' does not fit measure kind "
                                     f"'{kind_name}'", path, f"allowed: {', '.join(kinds[kind_name].aggregations)}")
        column = _field(m, "expression", str, path)
        if not column.isidentifier():
            raise UnsupportedFeature(f"metric '{name}': expression must be one column, got '{column}'", path)
        metrics.append(Metric(name, agg, column, dataset(m, "model", path), kinds[kind_name]))

    dimensions = []
    for i, d in enumerate(_field(raw, "dimensions", list, "model")):
        path = f"model.dimensions[{i}]"
        name = _field(d, "name", str, path)
        # ponytail: the column is always the dimension name; add a column field when they differ
        dimensions.append(Dimension(name, dataset(d, "model", path), name))

    edges = []
    for i, r in enumerate(_field(raw, "relationships", list, "model")):
        path = f"model.relationships[{i}]"
        src, dst = dataset(r, "from", path), dataset(r, "to", path)
        src_col, dst_col = _field(r, "from_column", str, path), _field(r, "to_column", str, path)
        card = _field(r, "cardinality", str, path)
        if card not in CARDINALITIES:
            raise InvalidModel(f"unknown cardinality '{card}'", path, suggest(card, CARDINALITIES))
        if card in SAFE_CARDINALITIES:
            edges.append(Edge(dst, src, src_col, dst_col, card))
        if card == "one_to_one":
            edges.append(Edge(src, dst, dst_col, src_col, card))

    return Catalog(datasets, metrics, dimensions, edges)


def _only_kind(agg, measure_kinds, path):
    """The measure kind of a metric that names none: the one installed kind that allows its aggregation."""
    fits = [k.name for k in measure_kinds if agg in k.aggregations]
    if len(fits) > 1:
        raise InvalidModel(f"aggregation '{agg}' fits several measure kinds: {', '.join(fits)}", path,
                           "declare measure_class")
    return fits[0] if fits else None


def _field(raw, key, kind, path):
    if not isinstance(raw, dict) or not isinstance(raw.get(key), kind):
        raise InvalidModel(f"'{key}' must be a {kind.__name__}", path)
    return raw[key]
