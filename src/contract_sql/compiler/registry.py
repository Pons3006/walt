"""The registry: what fills each socket. Every plug-in is checked once, when the registry is
built, so a wiring mistake stops the compiler before it answers anything.

Three ways to fill it, which combine freely:

    Registry.standard()                   the built-in plug-ins, from this package's entry points
    Registry.discover(allow=None)         every installed package's plug-ins, or only allowed ones
    registry.add(dialects=[...], ...)     objects from code
    registry.load("./my_extensions")      extension folders from disk
    registry.configure(totals={...})      override extension options

A registry never changes: each method returns a new one.
"""

import re
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any

from ..core import PLUGIN_API, form_schema
from ..core.diagnostics import ERROR_CODES, ExtensionConflict, UnknownDialect, suggest
from ..core.pass_runner import order
from ..core.plan_language import BLOCKS
from ..dialects import BUILT_IN_STRATEGIES, CAPABILITIES, CONSTRUCTS, Dialect
from ..extensions import load_extension, load_folder
from ..extensions.base import SOCKETS
from ..steps import STEPS

DISTRIBUTION = "contract-sql"
# Registry argument -> entry-point group. Plug-in packages declare entries in these groups.
GROUPS = {
    "extensions": "contract_sql.extensions",  # names a package that holds manifest.toml and extension.py
    "dialects": "contract_sql.dialects",
    "strategies": "contract_sql.strategies",  # another way to write one construct for some dialects
    "measure_kinds": "contract_sql.measure_kinds",
    "catalog_adapters": "contract_sql.catalog_adapters",  # the entry name is the model format
    "policies": "contract_sql.policies",
    "rewrite_rules": "contract_sql.rewrite_rules",
    "upgraders": "contract_sql.upgraders",
}
LISTS = ("extensions", "dialects", "strategies", "measure_kinds", "policies", "rewrite_rules", "upgraders")


class Registry:
    def __init__(self, extensions=(), dialects=(), strategies=(), measure_kinds=(), catalog_adapters=None, policies=(),
                 rewrite_rules=(), upgraders=(), options=None, model_format="json", steps=STEPS):
        # Plug-ins by kind. Values differ in type (tuples, dicts, a string), hence Any.
        self._parts: dict[str, Any] = dict(extensions=tuple(extensions), dialects=tuple(dialects), strategies=tuple(strategies),
                           measure_kinds=tuple(measure_kinds),
                           catalog_adapters=dict(catalog_adapters or {}), policies=tuple(policies),
                           rewrite_rules=tuple(rewrite_rules), upgraders=tuple(upgraders),
                           options={k: dict(v) for k, v in (options or {}).items()}, model_format=model_format,
                           steps=tuple(steps))
        self.defs = _defs(self._parts["extensions"])
        self.extensions = _order(_configure(self._parts["extensions"], self._parts["options"]), self.defs)
        self.dialects = _dialects(self._parts["dialects"])
        # Plug-in strategies are tried before the built-in ones, which always end in a plain form.
        self.strategies = _strategies(self._parts["strategies"]) + BUILT_IN_STRATEGIES
        self.measure_kinds = tuple(_by_name(self._parts["measure_kinds"], "measure kind").values())
        for kind in ("upgraders", "policies", "rewrite_rules"):
            names = [p.name for p in self._parts[kind]]
            if None in names or len(set(names)) != len(names):
                raise ExtensionConflict(f"every one of the {kind.replace('_', ' ')} needs a unique name")
        self.upgraders, self.policies = self._parts["upgraders"], self._parts["policies"]
        self.rewrite_rules = self._parts["rewrite_rules"]
        self.catalog_adapters = self._parts["catalog_adapters"]
        self.model_format = model_format
        self.steps = self._parts["steps"]

    # Building registries

    @classmethod
    def standard(cls):
        """The built-in plug-ins only. Installed third-party packages are ignored."""
        return cls.discover(allow={DISTRIBUTION})

    @classmethod
    def discover(cls, allow=None):
        """Plug-ins from installed packages' entry points. `allow` limits them to the named
        distributions; None loads every installed plug-in, which runs their code."""
        allowed = None if allow is None else {_normal(a) for a in allow}
        parts: dict[str, Any] = {kind: [] for kind in LISTS}
        adapters = {}
        installed = entry_points()  # one scan of the installed packages, not one per group
        for kind, group in GROUPS.items():
            for ep in sorted(installed.select(group=group), key=lambda ep: (ep.name, _distribution(ep))):
                source = _distribution(ep)
                if allowed is not None and source not in allowed:
                    continue
                try:
                    loaded = ep.load()
                except Exception as e:
                    raise ExtensionConflict(f"plug-in '{ep.name}' from '{source}' failed to load: {e}") from e
                if kind == "extensions":
                    parts[kind].append(load_extension(Path(loaded.__file__).parent, loaded.__name__))
                elif kind == "catalog_adapters":
                    if ep.name in adapters:
                        raise ExtensionConflict(f"two packages provide the catalog adapter '{ep.name}'")
                    adapters[ep.name] = loaded
                else:
                    parts[kind].append(loaded)
        return cls(**parts, catalog_adapters=adapters)

    def add(self, **plugins):
        """A new registry with more plug-ins, given by kind: extensions, dialects, strategies,
        measure_kinds, policies, rewrite_rules, upgraders, or catalog_adapters as {format: function}."""
        parts = dict(self._parts)
        for kind, values in plugins.items():
            if kind == "catalog_adapters":
                clash = set(values) & set(parts[kind])
                if clash:
                    raise ExtensionConflict(f"catalog adapter '{sorted(clash)[0]}' is already registered")
                parts[kind] = {**parts[kind], **values}
            elif kind in LISTS:
                parts[kind] = parts[kind] + tuple(values)
            else:
                raise TypeError(f"unknown plug-in kind '{kind}'")
        return Registry(**parts)

    def load(self, path):
        """A new registry with the extension folders found at `path`."""
        return self.add(extensions=load_folder(path))

    def configure(self, **options):
        """A new registry with extension options overridden, as extension_key={option: value}."""
        merged = {k: dict(v) for k, v in self._parts["options"].items()}
        for key, values in options.items():
            merged[key] = {**merged.get(key, {}), **values}
        return Registry(**{**self._parts, "options": merged})

    def using(self, model_format):
        """A new registry that reads semantic models with another catalog adapter."""
        return Registry(**{**self._parts, "model_format": model_format})

    # Lookups

    def dialect(self, name):
        """The dialect for "name" or "name@version"."""
        base, _, version = str(name).partition("@")
        if base not in self.dialects:
            raise UnknownDialect(f"unknown dialect '{name}'", hint=suggest(base, self.dialects))
        if not version:
            return self.dialects[base]
        try:
            return self.dialects[base].at(version)
        except ValueError as e:
            raise UnknownDialect(f"unknown dialect '{name}'", hint=str(e)) from None

    @property
    def catalog_adapter(self):
        if self.model_format not in self.catalog_adapters:
            raise ExtensionConflict(f"no catalog adapter for model format '{self.model_format}'")
        return self.catalog_adapters[self.model_format]


def _distribution(ep):
    if ep.dist is None:
        return "unknown"
    # The name from the .dist-info folder. ep.dist.name parses METADATA, which imports the
    # email package and makes the first call about 5 ms slower. Fall back to it if absent.
    return _normal(getattr(ep.dist, "_normalized_name", None) or ep.dist.name)


def _normal(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def _by_name(plugins, kind):
    named = {}
    for p in plugins:
        if p.name in named:
            raise ExtensionConflict(f"two {kind}s are named '{p.name}'")
        named[p.name] = p
    return named


def _dialects(dialects):
    for d in dialects:
        if not isinstance(d, Dialect):
            raise ExtensionConflict(f"{d!r} is not a Dialect")
    return _by_name(dialects, "dialect")


def _strategies(strategies):
    seen = set()
    for s in strategies:
        if s.construct not in CONSTRUCTS:
            raise ExtensionConflict(f"strategy '{s.name}' is for unknown construct '{s.construct}'")
        for c in s.needs:
            if c not in CAPABILITIES:
                raise ExtensionConflict(f"strategy '{s.name}' needs unknown capability '{c}'")
        if (s.construct, s.name) in seen or any(s.construct == b.construct and s.name == b.name
                                                for b in BUILT_IN_STRATEGIES):
            raise ExtensionConflict(f"two strategies for '{s.construct}' are named '{s.name}'")
        seen.add((s.construct, s.name))
    return tuple(sorted(strategies, key=lambda s: (s.construct, s.name)))


def _defs(extensions):
    defs = {}
    for e in extensions:
        for name, schema in e.manifest.defs.items():
            if name in defs:
                raise ExtensionConflict(f"schema definition '{name}' is declared twice")
            defs[name] = schema
    return defs


def _configure(extensions, options):
    keys = {e.key for e in extensions}
    for key in options:
        if key not in keys:
            raise ExtensionConflict(f"options given for '{key}', which is not registered")
    configured = []
    for e in extensions:
        given = options.get(e.key, {})
        for name, value in given.items():
            if name not in e.manifest.options:
                raise ExtensionConflict(f"extension '{e.key}' has no option '{name}'",)
            if type(value) is not type(e.manifest.options[name]):
                raise ExtensionConflict(f"option '{e.key}.{name}' must be a {type(e.manifest.options[name]).__name__}")
        e = e.configured(given) if given else e
        try:
            e.check_options()
        except ValueError as error:
            raise ExtensionConflict(f"extension '{e.key}': {error}") from None
        configured.append(e)
    return configured


def _order(extensions, defs):
    by_field = {}
    for e in extensions:
        m = e.manifest
        if m.api != PLUGIN_API:
            raise ExtensionConflict(f"extension '{m.extension}' is written for plug-in API {m.api}; "
                                    f"this compiler has API {PLUGIN_API}")
        if not isinstance(m.field, str) or not m.field:
            raise ExtensionConflict(f"extension '{m.extension}' owns no form field")
        if m.field in by_field:
            raise ExtensionConflict(f"two extensions claim the form field '{m.field}'")
        if m.socket not in SOCKETS:
            raise ExtensionConflict(f"extension '{m.extension}' fills unknown socket '{m.socket}'")
        for value, known, what in ((m.needs, CAPABILITIES, "capability"), (m.lowers_to, BLOCKS, "block"),
                                   (tuple(m.checks), ERROR_CODES, "error code")):
            for v in value:
                if v not in known:
                    raise ExtensionConflict(f"extension '{m.extension}' names unknown {what} '{v}'")
        try:
            form_schema.check(m.schema, defs, f"{m.extension} schema")
            for name, schema in m.defs.items():
                form_schema.check(schema, defs, f"{m.extension} defs.{name}")
        except ValueError as error:
            raise ExtensionConflict(str(error)) from None
        by_field[m.field] = e
    for e in extensions:
        for field in e.manifest.after:
            if field not in by_field:
                raise ExtensionConflict(f"extension '{e.manifest.extension}' must run after '{field}', "
                                        "which is not registered")
    lowering_order = order({e.key: set(e.manifest.after) for e in extensions}, "extension dependencies")
    return tuple(by_field[field] for field in lowering_order)
