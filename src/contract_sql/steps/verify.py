"""Verify: check types and grain again, after the rewrite rules have changed the plan.
A failure here is a compiler bug, and no SQL is written."""

from ..core.checker import verify
from ..core.pass_runner import Step


def step(registry):
    def run(state):
        plan = state["rewritten"]
        verify(plan)
        return {"verified": plan}

    return Step("verify", ("rewritten",), ("verified",), run)
