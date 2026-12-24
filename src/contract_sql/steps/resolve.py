"""Resolve: build the catalog with its adapter, then turn every name into a catalog object."""

from dataclasses import dataclass

from ..core.pass_runner import Step


@dataclass(frozen=True)
class Query:
    specs: dict  # form field -> the owning extension's resolved spec
    catalog: object


def step(registry):
    def run(state):
        catalog = registry.catalog_adapter(state["model"], registry.measure_kinds)
        specs = {e.key: e.resolve(state["specs"][e.key], catalog, e.key) for e in registry.extensions}
        return {"query": Query(specs, catalog)}

    return Step("resolve", ("specs", "model"), ("query",), run)
