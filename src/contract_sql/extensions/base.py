"""The extension interface. An extension is one folder with one manifest:

    compare/
      manifest.toml     the plug-in API version, which socket it fills, the form field it owns
                        and that field's schema, its checks, the blocks it lowers to, the
                        capabilities it needs and its options
      extension.py      the hooks: read, resolve, check, lower; defines EXTENSION

Sample contracts that prove an extension works are test data. They live with the tests
of whoever wrote the extension, never in the extension folder.

The read step validates the field against the manifest's schema before read() sees it.
"""

import copy
import dataclasses
import tomllib
from dataclasses import dataclass
from pathlib import Path

from ..core.diagnostics import InvalidContract, UnsupportedFeature, suggest

SOCKETS = ("lowering",)  # the only socket extensions fill today; policies and rewrite rules have their own


@dataclass(frozen=True)
class Manifest:
    extension: str
    field: str  # the form field this extension owns
    api: int | None = None  # the plug-in API version this manifest was written for
    version: str = "1.0.0"
    socket: str = "lowering"
    required: bool = False  # whether every form must have the field
    schema: dict = dataclasses.field(default_factory=dict)  # the field's shape, in the form_schema subset of JSON Schema
    defs: dict = dataclasses.field(default_factory=dict)  # named schemas other manifests may $ref
    after: tuple = ()  # extensions whose lowering must run first
    needs: tuple = ()  # dialect capabilities required; empty when every block has a fallback
    lowers_to: tuple = ()  # plan-language blocks the lowering may produce
    checks: dict = dataclasses.field(default_factory=dict)  # diagnostic code -> when this extension raises it
    options: dict = dataclasses.field(default_factory=dict)  # option name -> default; callers may override
    source: Path | None = None  # the folder it was loaded from

    @classmethod
    def load(cls, folder):
        folder = Path(folder)
        data = tomllib.loads((folder / "manifest.toml").read_text())
        form = data.pop("form", {})
        tuples = {k: tuple(data.pop(k, ())) for k in ("after", "needs", "lowers_to")}
        return cls(field=form.get("field"), required=form.get("required", False), schema=form.get("schema", {}),
                   defs=form.get("defs", {}), source=folder, **tuples, **data)


class Extension:
    def __init__(self, manifest, options=None):
        self.manifest = manifest
        self.options = {**copy.deepcopy(manifest.options), **(options or {})}

    @property
    def key(self):
        return self.manifest.field

    @property
    def version(self):
        return self.manifest.version

    def configured(self, options):
        """The same extension with some options overridden."""
        return type(self)(self.manifest, {**self.options, **options})

    def check_options(self):
        """Refuse option values this extension cannot use. Raise ValueError with the reason."""

    def read(self, raw, path):
        """Build this extension's spec from its field, already validated against the schema.
        `raw` is None when the field is absent."""
        return raw

    def resolve(self, spec, catalog, path):
        """Turn names into catalog objects."""
        return spec

    def check(self, query):
        """Meaning rules that span fields. `query.specs` holds every extension's resolved spec."""

    def lower(self, spec, query, builder):
        """Add this extension's predicates, keys, measures and columns to the plan builder."""

    def used(self, spec):
        """Whether this contract uses the extension, for the lineage stamp and capability checks."""
        return bool(spec)


def expect_object(raw, allowed, path):
    if not isinstance(raw, dict):
        raise InvalidContract("must be an object", path)
    for key in raw:
        if key not in allowed:
            raise UnsupportedFeature(f"'{key}' is not supported", f"{path}.{key}", suggest(key, allowed))
    return raw

