"""Lower: each extension adds to the plan builder, in the order the manifests declare.
After this step no extension name remains: only building blocks."""

from ..core.pass_runner import Step
from ..core.plan_language import PlanBuilder


def step(registry):
    def run(state):
        query = state["checked"]
        builder = PlanBuilder(query.catalog)
        for extension in registry.extensions:
            extension.lower(query.specs[extension.key], query, builder)
        return {"plan": builder.build()}

    return Step("lower", ("checked",), ("plan",), run)
