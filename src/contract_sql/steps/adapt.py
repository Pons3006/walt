"""Adapt: rewrite the verified plan for one dialect. Refuse an extension whose needed
capability the dialect lacks, then let the dialect layer choose a strategy for every
construct, check functions and names, and gate the result."""

from ..core.diagnostics import DialectUnsupported
from ..core.pass_runner import Step
from ..dialects import adapt


def step(registry):
    def run(state):
        dialect = registry.dialect(state["dialect"])
        specs = state["query"].specs
        used = tuple(e for e in registry.extensions if e.used(specs[e.key]))
        for extension in used:
            missing = [c for c in extension.manifest.needs if not dialect.has(c)]
            if missing:
                raise DialectUnsupported(f"'{extension.key}' needs {', '.join(missing)}, which {dialect.label} lacks",
                                         extension.key)
        physical, strategies = adapt(state["verified"], dialect, registry.strategies)
        return {"physical": physical, "target": dialect, "used": used, "strategies": strategies}

    return Step("adapt", ("verified", "query", "dialect"), ("physical", "target", "used", "strategies"), run)
