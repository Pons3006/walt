"""Verify: check types and grain, and that every policy condition survived the rewrites.
A failure here is a compiler bug, and no SQL is written."""

from ..core.checker import require, verify
from ..core.pass_runner import Step


def step(registry):
    def run(state):
        plan = state["rewritten"]
        verify(plan)
        require(plan, [condition for _, condition in state["protections"]])
        return {"verified": plan}

    return Step("verify", ("rewritten", "protections"), ("verified",), run)
