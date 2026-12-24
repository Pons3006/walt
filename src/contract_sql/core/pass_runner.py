"""The pass runner. Each step declares what it needs and what it provides; the runner
orders steps from those declarations once, at start-up, and refuses a cycle or a need
nobody provides. Adding a step never means editing a list of steps."""

from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter

from .diagnostics import ExtensionConflict


@dataclass(frozen=True)
class Step:
    name: str
    needs: tuple
    provides: tuple
    run: object  # callable(state: dict) -> dict with exactly the provided keys


def order(graph, what):
    """Topological order of {name: names it must come after}, stable for equal inputs."""
    try:
        return tuple(TopologicalSorter(graph).static_order())
    except CycleError as e:
        raise ExtensionConflict(f"{what} form a cycle: {' -> '.join(e.args[1])}") from None


class Pipeline:
    def __init__(self, steps, inputs):
        providers = {name: None for name in inputs}
        for step in steps:
            for value in step.provides:
                if value in providers:
                    raise ExtensionConflict(f"'{value}' is provided twice, by '{providers[value]}' and '{step.name}'")
                providers[value] = step.name
        graph = {}
        for step in steps:
            missing = [n for n in step.needs if n not in providers]
            if missing:
                raise ExtensionConflict(f"step '{step.name}' needs {missing}, which no step provides")
            graph[step.name] = {providers[n] for n in step.needs if providers[n] is not None}
        by_name = {step.name: step for step in steps}
        self.steps = tuple(by_name[name] for name in order(graph, "steps"))

    def run(self, **inputs):
        state = dict(inputs)
        for step in self.steps:
            state.update(step.run(state))
        return state
