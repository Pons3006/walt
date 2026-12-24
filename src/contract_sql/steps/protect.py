"""Protect: add every policy's conditions to the plan, after the form is read, so nothing
the form says can remove them. The joins a condition needs come from the catalog."""

from ..core.pass_runner import Step
from ..core.plan_language import Col, fact_table, restrict, walk


def step(registry):
    def run(state):
        plan, catalog = state["plan"], state["query"].catalog
        fact = fact_table(plan)
        protections = []
        for policy in registry.policies:
            for condition in policy.conditions(catalog, state["context"]):
                edges = []
                for node in walk(condition):
                    if isinstance(node, Col) and node.table != fact:
                        edges += [e for e in catalog.join_path(fact, node.table, f"policy {policy.name}")
                                  if e not in edges]
                plan = restrict(plan, condition, edges)
                protections.append((policy.name, condition))
        return {"protected": plan, "protections": tuple(protections)}

    return Step("protect", ("plan", "query", "context"), ("protected", "protections"), run)
