"""The package boundaries, checked from the source instead of trusted to review.

Each layer changes for one reason and may import only the layers below it:

    core        a new building block            imports nothing in the package
    measures    a new kind of number            core
    catalog     a new model format              core, measures
    upgraders   a new form version              core
    extensions  a new kind of question          core, catalog, measures
    policies    a new access rule               core, catalog
    rewrites    a new optimization              core, catalog
    dialects    a new database or SQL form      core
    steps       a new step in the trip          the layers above, never compiler
    compiler    how the parts are wired         everything
    testing     the conformance kit             core, compiler

plugins.py, at the top of the package, is the public plug-in contract: it re-exports
from every layer and nothing inside the package imports it.
"""

import ast
import re
import sys
from pathlib import Path

import pytest

from helpers import STANDARD

PACKAGE = Path(__file__).parent.parent.parent / "src" / "contract_sql"
ALLOWED = {
    "core": {"core"},
    "measures": {"core", "measures"},
    "catalog": {"core", "measures", "catalog"},
    "upgraders": {"core", "upgraders"},
    "extensions": {"core", "catalog", "measures", "extensions"},
    "policies": {"core", "catalog", "policies"},
    "rewrites": {"core", "catalog", "rewrites"},
    "dialects": {"core", "dialects"},
    "steps": {"core", "catalog", "dialects", "steps"},
    "compiler": {"core", "measures", "catalog", "upgraders", "extensions", "policies", "rewrites", "dialects", "steps",
                 "compiler"},
    "testing": {"core", "compiler", "testing"},
}
PAST_LOWERING = ("core", "dialects", "policies", "rewrites", "steps")
MODULES = sorted(p for p in PACKAGE.rglob("*.py") if p.parent != PACKAGE)


def layer_of(path):
    return path.relative_to(PACKAGE).parts[0]


def imports(path):
    """(layer imported, line) for every in-package import, and every outside module imported."""
    inside, outside = [], []
    here = path.relative_to(PACKAGE).parts[:-1]
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.ImportFrom) and node.level:
            target = here[:len(here) - node.level + 1] + tuple((node.module or "").split("."))
            target = [part for part in target if part]
            inside.append((target[0] if target else None, node.lineno))
        elif isinstance(node, ast.ImportFrom):
            outside.append(((node.module or "").split(".")[0], node.lineno))
        elif isinstance(node, ast.Import):
            outside += [(alias.name.split(".")[0], node.lineno) for alias in node.names]
    return inside, outside


def test_every_module_belongs_to_a_layer():
    assert {layer_of(p) for p in MODULES} == set(ALLOWED)


@pytest.mark.parametrize("path", MODULES, ids=lambda p: str(p.relative_to(PACKAGE)))
def test_imports_respect_layers(path):
    inside, _ = imports(path)
    layer = layer_of(path)
    for target, line in inside:
        assert target in ALLOWED[layer], f"{path.name}:{line}: {layer} may not import {target}"


@pytest.mark.parametrize("path", sorted(PACKAGE.rglob("*.py")), ids=lambda p: str(p.relative_to(PACKAGE)))
def test_compiler_uses_only_the_standard_library(path):
    _, outside = imports(path)
    for module, line in outside:
        assert module in sys.stdlib_module_names or module == "contract_sql", f"{path.name}:{line}: imports {module}"


def test_nothing_past_lowering_names_an_extension():
    keys = [e.key for e in STANDARD.extensions]
    for path in MODULES:
        if layer_of(path) in PAST_LOWERING:
            text = path.read_text()
            for key in keys:
                assert not re.search(rf"""["']{key}["']""", text), f"{path.name} names extension '{key}'"



@pytest.mark.parametrize("path", MODULES, ids=lambda p: str(p.relative_to(PACKAGE)))
def test_nothing_inside_imports_the_public_plugin_module(path):
    text = path.read_text()
    assert not re.search(r"from \.+plugins import|import contract_sql\.plugins", text), path.name


def test_importing_the_package_runs_no_plugin_code():
    import subprocess
    code = ("import sys, contract_sql; "
            "print(any(m.endswith('.extension') for m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip()
    assert out == "False"
