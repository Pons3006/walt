"""Read: upgrade old form versions, refuse unknown fields, validate each field against its
extension's schema, then let the extension build its spec."""

from ..core import form_schema
from ..core.diagnostics import InvalidContract, UnsupportedFeature, suggest
from ..core.pass_runner import Step


def step(registry):
    def run(state):
        contract = state["contract"]
        for upgrader in registry.upgraders:
            if upgrader.applies(contract):
                contract = upgrader.upgrade(contract)
        if not isinstance(contract, dict):
            raise InvalidContract("the contract must be an object", "contract")
        fields = [e.key for e in registry.extensions]
        for key in contract:
            if key not in fields:
                raise UnsupportedFeature(f"'{key}' is not supported", key, suggest(key, fields))
        specs = {}
        for e in registry.extensions:
            value = contract.get(e.key)
            if value is None and e.manifest.required:
                raise InvalidContract("is required", e.key)
            if value is not None:
                form_schema.validate(value, e.manifest.schema, e.key, registry.defs)
            specs[e.key] = e.read(value, e.key)
        return {"specs": specs}

    return Step("read", ("contract",), ("specs",), run)
