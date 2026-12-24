"""A dialect is a profile plus a printer.

The profile is data, in TOML: capabilities (each true, false, or the engine version it
arrived in), semantic facts, a type map, a function catalog, spellings and probes. A
profile inherits from a parent and states only what differs. The printer is code, and a
dialect overrides only the printer methods where its spelling differs.
"""

import hashlib
import json
import re
import tomllib
from dataclasses import dataclass, field, replace
from functools import cached_property
from pathlib import Path

from ..core.plan_language import FUNCTIONS
from .printer import Printer

FILTER_CLAUSE = "filter_clause"
GROUPING_SETS = "grouping_sets"
NULLS_ORDERING = "nulls_ordering"
CAPABILITIES = (FILTER_CLAUSE, GROUPING_SETS, NULLS_ORDERING)

SECTIONS = ("capabilities", "semantics", "types", "functions", "spelling", "probes")
SEMANTICS = {"identifier_case": ("lower", "upper", "preserve"), "integer_division": ("truncates", "real"),
             "max_identifier_length": int}
REQUIRED = {"types": ("text", "real"), "spelling": ("quote", "true", "false")}
# Logical functions a function catalog may spell, with their argument counts: the
# aggregates, the zero guard, and the scalar functions of the plan language.
KNOWN_FUNCTIONS = {"sum": 1, "count_distinct": 1, "nullif": 2, **{f: n for f, (n, _) in FUNCTIONS.items()}}
PROFILES = Path(__file__).parent / "profiles"


@dataclass(frozen=True)
class Dialect:
    name: str
    profile: dict  # section -> {key: value}, after inheritance
    min_version: str | None = None
    printer: type = Printer
    version: str | None = None  # the engine version asked for; None means the newest
    removed: frozenset = field(default=frozenset())  # capabilities taken away by without()

    def __post_init__(self):
        _validate(self.name, self.profile, self.min_version)

    # Reading the profile

    @property
    def label(self):
        return self.name if self.version is None else f"{self.name}@{self.version}"

    def has(self, capability):
        if capability in self.removed:
            return False
        claim = self.profile["capabilities"].get(capability, False)
        if isinstance(claim, bool):
            return claim
        return self.version is None or _version(self.version) >= _version(claim)

    @property
    def semantics(self):
        return self.profile["semantics"]

    @property
    def types(self):
        return self.profile["types"]

    @property
    def functions(self):
        return self.profile["functions"]

    @property
    def spelling(self):
        return self.profile["spelling"]

    @property
    def probes(self):
        """{capability: query} for every capability this dialect has."""
        return {c: q for c, q in sorted(self.profile["probes"].items()) if self.has(c)}

    @cached_property
    def fingerprint(self):
        """A hash of everything that decides this dialect's SQL, for the lineage stamp."""
        data = {"profile": self.profile, "version": self.version, "removed": sorted(self.removed),
                "printer": f"{self.printer.__module__}.{self.printer.__qualname__}"}
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()

    # Making new dialects

    def extend(self, name, printer=None, min_version=None, **sections):
        """A child dialect: this profile with some keys of some sections replaced."""
        unknown = set(sections) - set(SECTIONS)
        if unknown:
            raise ValueError(f"dialect '{name}' has unknown section '{sorted(unknown)[0]}'")
        profile = {s: {**self.profile[s], **sections.get(s, {})} for s in SECTIONS}
        return Dialect(name, profile, min_version or self.min_version, printer or self.printer)

    def at(self, version):
        """The same dialect for one engine version."""
        if not re.fullmatch(r"\d+(\.\d+)*", version):
            raise ValueError(f"'{version}' is not a version number")
        if self.min_version is None:
            raise ValueError(f"{self.name} has no versions")
        if _version(version) < _version(self.min_version):
            raise ValueError(f"{self.name} supports versions {self.min_version} and later")
        return replace(self, version=version)

    def without(self, *capabilities):
        """The same dialect with capabilities removed: used to test every fallback."""
        removed = "-".join(sorted(capabilities))
        return replace(self, name=f"{self.name}-without-{removed}", removed=self.removed | set(capabilities))


def load_dialect(path, printer=None, bases=None):
    """A dialect from a profile file. `inherits` names its parent among `bases`, which
    defaults to the built-in dialects."""
    try:
        data = tomllib.loads(Path(path).read_text())
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"bad dialect profile {path}: {e}") from None
    name = data.pop("name", None)
    parent_name = data.pop("inherits", None)
    min_version = data.pop("min_version", None)
    unknown = set(data) - set(SECTIONS)
    if unknown:
        raise ValueError(f"dialect profile {path} has unknown key '{sorted(unknown)[0]}'")
    if parent_name is None:
        profile = {s: dict(data.get(s, {})) for s in SECTIONS}
        return Dialect(name, profile, min_version, printer or Printer)
    bases = BUILT_IN if bases is None else bases
    if parent_name not in bases:
        raise ValueError(f"dialect '{name}' inherits from unknown dialect '{parent_name}'")
    return bases[parent_name].extend(name, printer, min_version, **data)


def _version(text):
    return tuple(int(part) for part in text.split("."))


def _validate(name, profile, min_version):
    if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_-]*", name):
        raise ValueError(f"dialect name {name!r} must be lower case letters, digits, '_' or '-'")
    if min_version is not None and not re.fullmatch(r"\d+(\.\d+)*", str(min_version)):
        raise ValueError(f"dialect '{name}' has a bad min_version {min_version!r}")
    for section in SECTIONS:
        if not isinstance(profile.get(section), dict):
            raise ValueError(f"dialect '{name}' is missing the [{section}] section")
    for capability, claim in profile["capabilities"].items():
        if capability not in CAPABILITIES:
            raise ValueError(f"dialect '{name}' names unknown capability '{capability}'")
        if not isinstance(claim, bool) and not (isinstance(claim, str) and re.fullmatch(r"\d+(\.\d+)*", claim)):
            raise ValueError(f"dialect '{name}': capability '{capability}' must be true, false or a version")
        if isinstance(claim, str) and min_version is None:
            raise ValueError(f"dialect '{name}': capability '{capability}' names a version, so set min_version")
    for capability in profile["probes"]:
        if capability not in CAPABILITIES:
            raise ValueError(f"dialect '{name}' has a probe for unknown capability '{capability}'")
    for key, allowed in SEMANTICS.items():
        value = profile["semantics"].get(key)
        ok = isinstance(value, int) and not isinstance(value, bool) and value > 0 if allowed is int else value in allowed
        if not ok:
            raise ValueError(f"dialect '{name}': semantics.{key} must be {'a positive integer' if allowed is int else allowed}")
    for section, known in (("semantics", SEMANTICS), ("spelling", REQUIRED["spelling"]),
                           ("types", REQUIRED["types"])):
        for key in profile[section]:
            if key not in known:
                raise ValueError(f"dialect '{name}' has unknown key {section}.{key}")
    for function, template in profile["functions"].items():
        if function not in KNOWN_FUNCTIONS:
            raise ValueError(f"dialect '{name}' spells unknown function '{function}'")
        arity = KNOWN_FUNCTIONS[function]
        try:
            ok = isinstance(template, str) and template.format(*["x"] * arity) and all(
                "{" + str(i) + "}" in template for i in range(arity))
        except (IndexError, KeyError, ValueError):
            ok = False
        if not ok:
            raise ValueError(f"dialect '{name}': function '{function}' needs a template using {{0}} to {{{arity - 1}}}")
    for section, keys in REQUIRED.items():
        for key in keys:
            if not isinstance(profile[section].get(key), str):
                raise ValueError(f"dialect '{name}' needs {section}.{key}")
    if len(profile["spelling"]["quote"]) != 1:
        raise ValueError(f"dialect '{name}': spelling.quote must be one character")


BUILT_IN = {}
for _name in ("ansi", "duckdb", "postgres"):
    BUILT_IN[_name] = load_dialect(PROFILES / f"{_name}.toml", bases=BUILT_IN)
ANSI, DUCKDB, POSTGRES = BUILT_IN["ansi"], BUILT_IN["duckdb"], BUILT_IN["postgres"]
