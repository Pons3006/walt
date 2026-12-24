"""Spell: print the adapted plan with the dialect's printer. No decisions are left."""

from ..core.pass_runner import Step
from ..dialects import spell


def step(registry):
    def run(state):
        return {"sql": spell(state["physical"], state["target"])}

    return Step("spell", ("physical", "target"), ("sql",), run)
