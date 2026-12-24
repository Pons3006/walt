"""Extensions plug in without core changes, and manifest mistakes fail when the registry is built."""

from dataclasses import replace
from pathlib import Path

import pytest

from contract_sql import Compiler, ExtensionConflict, Registry, UnsupportedFeature, compile_contract
from contract_sql.dialects import DUCKDB, GROUPING_SETS
from contract_sql.plugins import Extension, Lit, Manifest
from helpers import COMPILER, STANDARD

REVENUE = {"metrics": [{"name": "total_revenue"}]}
NOTE = Manifest(extension="note", field="note", api=1, after=("metrics",), lowers_to=("compute",),
                schema={"type": "string"})
DIALECTS = tuple(d for d in COMPILER.registry.dialects.values() if d.name not in STANDARD.dialects)


class Note(Extension):
    """A toy extension: a constant text column. Written only against the plug-in contract."""

    def lower(self, spec, query, builder):
        if spec is not None:
            builder.columns.append(("note", Lit(spec), self.key))


def with_note(manifest=NOTE):
    return STANDARD.add(extensions=[Note(manifest)])


def test_standard_registry_holds_the_built_ins():
    assert sorted(e.key for e in STANDARD.extensions) == ["compare", "filters", "group_by", "metrics", "totals"]
    assert sorted(STANDARD.dialects) == ["ansi", "duckdb", "postgres"]
    root = Path(STANDARD.extensions[0].manifest.source).parent
    folders = sorted(p.name for p in root.iterdir() if (p / "manifest.toml").exists())
    assert folders == sorted(e.manifest.extension for e in STANDARD.extensions)


def test_an_empty_registry_knows_nothing(model):
    empty = Registry(dialects=[DUCKDB], catalog_adapters=STANDARD.catalog_adapters)
    with pytest.raises(UnsupportedFeature, match="'metrics' is not supported"):
        Compiler(empty).compile(model, REVENUE, "duckdb")


def test_a_new_extension_plugs_in_without_core_changes(model, db):
    compiler = Compiler(with_note().add(dialects=DIALECTS))
    sql = compiler.compile(model, {**REVENUE, "note": "draft"}, db.dialect).sql
    assert db.query(sql) == (["total_revenue", "note"], [(1160.0, "draft")])


def test_the_schema_validates_a_new_field(model):
    with pytest.raises(Exception, match=r"\[CONTRACT_INVALID\] at note: must be a string"):
        Compiler(with_note()).compile(model, {**REVENUE, "note": 3}, "duckdb")


def test_unregistered_fields_are_refused(model):
    with pytest.raises(UnsupportedFeature, match="'note' is not supported"):
        compile_contract(model, {**REVENUE, "note": "draft"}, "duckdb")


def test_an_extension_needing_a_missing_capability_is_refused(model):
    plain = DUCKDB.without(GROUPING_SETS)
    compiler = Compiler(with_note(replace(NOTE, needs=(GROUPING_SETS,))).add(dialects=[plain]))
    compiler.compile(model, {**REVENUE, "note": "x"}, "duckdb")
    with pytest.raises(UnsupportedFeature, match="grouping_sets"):
        compiler.compile(model, {**REVENUE, "note": "x"}, plain.name)
    compiler.compile(model, REVENUE, plain.name)  # unused, so no refusal


@pytest.mark.parametrize("change, mentions", [
    (dict(field="metrics"), "two extensions claim the form field 'metrics'"),
    (dict(field=None), "owns no form field"),
    (dict(api=2), "written for plug-in API 2"),
    (dict(api=None), "written for plug-in API None"),
    (dict(socket="sorcery"), "unknown socket"),
    (dict(after=("limit",)), "'limit', which is not registered"),
    (dict(needs=("qualify",)), "unknown capability 'qualify'"),
    (dict(lowers_to=("window",)), "unknown block 'window'"),
    (dict(checks={"NOTE_TOO_LONG": "x"}), "unknown error code 'NOTE_TOO_LONG'"),
    (dict(schema={"type": "text"}), "unknown type 'text'"),
    (dict(schema={"pattern": "^a"}), "unknown schema keyword 'pattern'"),
    (dict(schema={"$ref": "#/defs/nothing"}), "unknown \\$ref"),
    (dict(defs={"filter": {}}), "schema definition 'filter' is declared twice"),
])
def test_registry_refuses_bad_manifests(change, mentions):
    with pytest.raises(ExtensionConflict, match=mentions):
        with_note(replace(NOTE, **change))


def test_registry_refuses_a_cycle():
    loop = Note(replace(NOTE, extension="loop", field="loop", after=("loop2",)))
    loop2 = Note(replace(NOTE, extension="loop2", field="loop2", after=("loop",)))
    with pytest.raises(ExtensionConflict, match="cycle"):
        STANDARD.add(extensions=[loop, loop2])


def test_registry_refuses_duplicates():
    with pytest.raises(ExtensionConflict, match="duckdb"):
        STANDARD.add(dialects=[DUCKDB])
    with pytest.raises(ExtensionConflict, match="json"):
        STANDARD.add(catalog_adapters={"json": lambda raw, kinds: None})
    with pytest.raises(TypeError, match="widgets"):
        STANDARD.add(widgets=[1])


def test_lowering_order_follows_manifests():
    order = [e.key for e in Registry(extensions=tuple(reversed(STANDARD.extensions))).extensions]
    assert order.index("group_by") < order.index("metrics") < order.index("compare") < order.index("totals")


def test_registries_never_change():
    bigger = STANDARD.add(extensions=[Note(NOTE)])
    assert "note" in [e.key for e in bigger.extensions]
    assert "note" not in [e.key for e in STANDARD.extensions]


def test_manifest_loads_from_toml(tmp_path):
    (tmp_path / "manifest.toml").write_text(
        'api = 1\nextension = "note"\nversion = "2.1.0"\nafter = ["metrics"]\nlowers_to = ["compute"]\n'
        '[form]\nfield = "note"\nrequired = true\nschema = { type = "string" }\n[options]\nlabel = "x"\n'
        '[checks]\nCONTRACT_INVALID = "not text"\n')
    m = Manifest.load(tmp_path)
    assert (m.api, m.field, m.version, m.after, m.lowers_to, m.required, m.schema, m.options, m.checks) == (
        1, "note", "2.1.0", ("metrics",), ("compute",), True, {"type": "string"}, {"label": "x"},
        {"CONTRACT_INVALID": "not text"})
    assert m.source == tmp_path
