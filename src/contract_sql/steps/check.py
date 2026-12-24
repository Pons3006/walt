"""Check: meaning rules that span fields, such as "a grand total needs a group_by"."""

from ..core.pass_runner import Step


def step(registry):
    def run(state):
        for extension in registry.extensions:
            extension.check(state["query"])
        return {"checked": state["query"]}

    return Step("check", ("query",), ("checked",), run)
