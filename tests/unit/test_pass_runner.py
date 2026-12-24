"""The pass runner orders steps from what each needs and provides, and refuses bad wiring."""

import pytest

from contract_sql import ExtensionConflict
from contract_sql.core.pass_runner import Pipeline, Step


def test_pipeline_orders_steps_from_needs_and_provides():
    def step(name, needs, provides):
        return Step(name, needs, provides, lambda state: {p: name for p in provides})

    steps = [step("c", ("b",), ("c",)), step("a", ("x",), ("a",)), step("b", ("a",), ("b",))]
    pipeline = Pipeline(steps, inputs=("x",))
    assert [s.name for s in pipeline.steps] == ["a", "b", "c"]
    assert pipeline.run(x=1)["c"] == "c"
    with pytest.raises(ExtensionConflict, match="no step provides"):
        Pipeline(steps, inputs=())
    with pytest.raises(ExtensionConflict, match="provided twice"):
        Pipeline(steps + [step("a2", ("x",), ("a",))], inputs=("x",))
    with pytest.raises(ExtensionConflict, match="cycle"):
        Pipeline([step("a", ("b",), ("a",)), step("b", ("a",), ("b",))], inputs=())
