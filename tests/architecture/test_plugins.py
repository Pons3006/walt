"""The three ways to plug in (installed packages, folders on disk, objects in code) and
extension options."""

import shutil
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

import pytest

from contract_sql import Compiler, ExtensionConflict, Registry, testing
from helpers import CASE, DATA_SQL, STANDARD

ROOT = Path(__file__).parent.parent.parent
REVENUE = {"metrics": [{"name": "total_revenue"}]}
B = CASE["B"].contract
C = CASE["C"].contract
PLUGIN = ROOT / "examples" / "plugin"

try:
    distribution("contract-sql-example-plugin")
    EXAMPLE_PLUGIN = True
except PackageNotFoundError:
    EXAMPLE_PLUGIN = False
needs_example_plugin = pytest.mark.skipif(not EXAMPLE_PLUGIN,
                                          reason="pip install -e examples/plugin to test discovery")


# Installed packages


@needs_example_plugin
def test_discover_finds_installed_plugins():
    found = Registry.discover()
    assert "note" in [e.key for e in found.extensions]
    assert "mysql" in found.dialects


@needs_example_plugin
def test_standard_and_allow_lists_ignore_other_packages():
    assert "mysql" not in Registry.standard().dialects
    only = Registry.discover(allow={"contract_sql_example_plugin", "contract-sql"})  # names are normalized
    assert "mysql" in only.dialects
    assert Registry.discover(allow=set()).extensions == ()


@needs_example_plugin
def test_example_plugin_passes_the_conformance_kit(model):
    import duckdb

    con = duckdb.connect()
    con.execute(DATA_SQL)

    def query(sql):
        cur = con.execute(sql)
        return [c[0] for c in cur.description], cur.fetchall()

    cases = list(CASE.values()) + testing.load_cases(PLUGIN / "tests" / "contracts")
    assert testing.check(Registry.discover(), "ansi", query, model, cases) == []


@needs_example_plugin
@pytest.mark.parametrize("name", "ABC")
def test_example_mysql_dialect_matches_its_golden_sql(model, name):
    """No MySQL server runs here, so the plug-in's own goldens pin its SQL.
    Run with UPDATE_GOLDEN=1 to rewrite them after an intended change."""
    import os
    path = PLUGIN / "tests" / "golden" / f"{name}.mysql.sql"
    text = Compiler(Registry.discover()).compile(model, CASE[name].contract, "mysql").sql + "\n"
    if os.environ.get("UPDATE_GOLDEN"):
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
    assert path.read_text() == text


@needs_example_plugin
def test_example_mysql_printer_overrides_only_what_differs(model):
    from contract_sql_example.mysql import MYSQL
    from contract_sql.plugins import ANSI
    contract = {"metrics": [{"name": "total_revenue"}],
                "filters": [{"field": "channel", "op": "=", "value": "On\\line's"}]}
    sql = Compiler(Registry.discover()).compile(model, contract, "mysql").sql
    assert "'On\\\\line''s'" in sql  # backslash doubled for MySQL, quote doubled as in SQL
    assert "`fact_sales`.`channel`" in sql
    assert MYSQL.functions["sum"] == ANSI.functions["sum"]  # inherited, not repeated
    assert MYSQL.types == {"text": "CHAR", "real": "DOUBLE"}


def test_conformance_kit_reports_wrong_rows(model):
    def wrong(sql):
        return ["x"], [(1,)]

    failures = testing.check(STANDARD, "duckdb", wrong, model, list(CASE.values()))
    assert len(failures) == len(CASE)
    assert "columns ['x']" in failures[0]


# Folders on disk


def test_load_a_folder_of_extensions(tmp_path, model):
    source = PLUGIN / "src" / "contract_sql_example" / "note"
    shutil.copytree(source, tmp_path / "note", ignore=shutil.ignore_patterns("__pycache__", "__init__.py"))
    registry = STANDARD.load(tmp_path)
    assert Compiler(registry).compile(model, {**REVENUE, "note": "draft"}, "duckdb").sql.count("'draft'") == 1
    single = STANDARD.load(tmp_path / "note")  # a folder that is itself an extension
    assert "note" in [e.key for e in single.extensions]


def test_load_refuses_a_folder_without_manifests(tmp_path):
    with pytest.raises(ExtensionConflict, match="no extension manifest"):
        STANDARD.load(tmp_path)


def test_load_refuses_a_folder_without_code(tmp_path):
    (tmp_path / "manifest.toml").write_text('api = 1\nextension = "x"\n[form]\nfield = "x"\n')
    with pytest.raises((ExtensionConflict, FileNotFoundError)):
        STANDARD.load(tmp_path)


def test_load_refuses_a_broken_manifest(tmp_path):
    (tmp_path / "manifest.toml").write_text("api = [\n")
    with pytest.raises(ExtensionConflict, match="bad manifest"):
        STANDARD.load(tmp_path)


# Options


def test_options_change_output_without_changing_defaults(db, model):
    custom = Compiler(STANDARD.configure(totals={"label": "All regions", "position": "first"}).add(
        dialects=[d for d in db_dialects() if d.name not in STANDARD.dialects]))
    rows = db.rows(custom.compile(model, C, db.dialect).sql)
    assert rows[0] == ("All regions", 8)
    assert [r[0] for r in rows[1:]] == ["North", "South", "West"]


def test_compare_column_names_come_from_options(db, model):
    custom = Compiler(STANDARD.configure(compare={"value_column": "{metric} {period}", "delta_column": "{metric} change",
                                                  "outputs": ["values", "delta"]}).add(
        dialects=[d for d in db_dialects() if d.name not in STANDARD.dialects]))
    plain_b = {k: v for k, v in B.items() if k != "compare"} | {"compare": {k: v for k, v in B["compare"].items()
                                                                           if k != "outputs"}}
    columns, rows = db.query(custom.compile(model, plain_b, db.dialect).sql)
    assert columns[1:] == ["total_revenue 2025", "total_revenue 2026", "total_revenue change"]


def test_compare_with_three_periods_and_a_base(db, model):
    contract = {"metrics": [{"name": "total_revenue"}],
                "compare": {"dimension": "fiscal_year", "periods": ["2024", "2025", "2026"], "primary": "2026",
                            "base": "2025", "outputs": ["values", "delta"]}}
    columns, rows = db.query(db.compile(model, contract))
    assert columns == ["total_revenue_2024", "total_revenue_2025", "total_revenue_2026", "total_revenue_delta"]
    assert rows == [(None, 450.0, 710.0, 260.0)]


def test_options_are_stamped(model):
    result = Compiler(STANDARD.configure(totals={"label": "All"})).compile(model, C, "duckdb")
    assert result.lineage["options"]["totals"] == {"label": "All", "position": "last"}
    assert result.lineage["model_format"] == "json"


@pytest.mark.parametrize("options, mentions", [
    ({"limit": {"n": 1}}, "options given for 'limit', which is not registered"),
    ({"totals": {"colour": "red"}}, "has no option 'colour'"),
    ({"totals": {"label": 1}}, "must be a str"),
    ({"totals": {"position": "middle"}}, "position must be 'first' or 'last'"),
    ({"group_by": {"nulls": "sometimes"}}, "nulls must be 'first' or 'last'"),
    ({"compare": {"value_column": "{metric}"}}, "must contain {period}"),
    ({"compare": {"delta_column": "{metric}_{who}"}}, "may use only"),
    ({"compare": {"outputs": ["ratio"]}}, "outputs must be distinct"),
])
def test_bad_options_are_refused(options, mentions):
    with pytest.raises(ExtensionConflict, match=mentions.replace("{", r"\{").replace("}", r"\}")):
        STANDARD.configure(**options)


def test_model_format_selects_the_catalog_adapter(model):
    with pytest.raises(ExtensionConflict, match="no catalog adapter for model format 'yaml'"):
        Compiler(STANDARD.using("yaml")).compile(model, REVENUE, "duckdb")


def db_dialects():
    from helpers import COMPILER
    return COMPILER.registry.dialects.values()
