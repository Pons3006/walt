"""Every compile is stamped with the versions and inputs that produced it."""

from contract_sql import compile_contract


def test_every_compile_is_stamped(model, contracts):
    first = compile_contract(model, contracts["B"], "duckdb").lineage
    assert first["compiler"] == "1.0.0"
    assert first["dialect"] == "duckdb"
    assert first["extensions"] == {"group_by": "1.0.0", "metrics": "1.0.0", "compare": "1.0.0", "totals": "1.0.0"}
    assert first["policies"] == [] and first["rewrites"] == ["inner_join_when_filtered"]
    assert len(first["contract_sha256"]) == 64
    assert compile_contract(model, contracts["B"], "duckdb").lineage == first
    assert compile_contract(model, contracts["C"], "duckdb").lineage["contract_sha256"] != first["contract_sha256"]
