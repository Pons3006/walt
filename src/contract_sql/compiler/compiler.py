"""The compiler: the pass runner over the registry's steps, plus the lineage stamp."""

from dataclasses import dataclass

from ..core.pass_runner import Pipeline
from .lineage import stamp
from .registry import Registry

VERSION = "1.0.0"
INPUTS = ("contract", "model", "dialect", "context")


@dataclass(frozen=True)
class CompileResult:
    sql: str
    plan: object  # the verified plan, before any dialect
    physical: object  # the plan adapted for the dialect, which the SQL prints
    lineage: dict  # enough to trace this answer later


class Compiler:
    def __init__(self, registry=None):
        self.registry = registry if registry is not None else Registry.standard()
        self.pipeline = Pipeline([make(self.registry) for make in self.registry.steps], inputs=INPUTS)

    def compile(self, semantic_model, contract, dialect, context=None):
        """`context` describes who is asking, for policies. The answer never depends on anything else."""
        state = self.pipeline.run(contract=contract, model=semantic_model, dialect=dialect, context=context)
        lineage = stamp(VERSION, state["target"], state["used"], contract, semantic_model, self.registry.model_format,
                        [name for name, _ in state["protections"]], state["rewrites"], state["strategies"])
        return CompileResult(state["sql"], state["verified"], state["physical"], lineage)
