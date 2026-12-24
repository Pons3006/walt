"""Rewrite: let each rewrite rule replace the plan with a cheaper one that has the same answer."""

from ..core.pass_runner import Step


def step(registry):
    def run(state):
        plan, applied = state["protected"], []
        for rule in registry.rewrite_rules:
            rewritten = rule.apply(plan, state["query"])
            if rewritten != plan:
                applied.append(rule.name)
            plan = rewritten
        return {"rewritten": plan, "rewrites": tuple(applied)}

    return Step("rewrite", ("protected", "query"), ("rewritten", "rewrites"), run)
