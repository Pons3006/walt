"""Form schemas: each extension's manifest describes its form field in a small subset of
JSON Schema, and the read step validates every field with it. Extensions keep only the
rules a schema cannot say, such as "the primary period must be one of the periods".

Supported keywords: type, enum, properties, required, additionalProperties, items,
minItems, maxItems, uniqueItems, minLength, description, and $ref to "#/defs/<name>".
A $ref may point at definitions from any installed manifest.
"""

import json
import math

from .diagnostics import InvalidContract, UnsupportedFeature, suggest

KEYWORDS = {"type", "enum", "properties", "required", "additionalProperties", "items", "minItems", "maxItems",
            "uniqueItems", "minLength", "description", "$ref"}
TYPES = ("object", "array", "string", "number", "integer", "boolean", "null")
NAMES = {"object": "object", "array": "list", "string": "string", "number": "number", "integer": "integer",
         "boolean": "boolean", "null": "null"}
REF = "#/defs/"


def check(schema, defs, where):
    """Refuse a schema that uses anything this validator does not understand."""
    if not isinstance(schema, dict):
        raise ValueError(f"{where}: a schema must be a table")
    unknown = set(schema) - KEYWORDS
    if unknown:
        raise ValueError(f"{where}: unknown schema keyword {sorted(unknown)[0]!r}")
    if "$ref" in schema:
        ref = schema["$ref"]
        if not (isinstance(ref, str) and ref.startswith(REF) and ref[len(REF):] in defs):
            raise ValueError(f"{where}: unknown $ref {ref!r}")
    for t in _types(schema):
        if t not in TYPES:
            raise ValueError(f"{where}: unknown type {t!r}")
    for name, sub in schema.get("properties", {}).items():
        check(sub, defs, f"{where}.properties.{name}")
    if "items" in schema:
        check(schema["items"], defs, f"{where}.items")
    for name in schema.get("required", ()):
        if name not in schema.get("properties", {}):
            raise ValueError(f"{where}: required '{name}' is not a property")


def validate(value, schema, path, defs):
    if "$ref" in schema:
        schema = defs[schema["$ref"][len(REF):]]
    types = _types(schema)
    if types and not any(_is(value, t) for t in types):
        if isinstance(value, float) and not math.isfinite(value) and {"number", "integer"} & set(types):
            raise InvalidContract("must be a finite number", path)
        raise InvalidContract(f"must be {_describe(types)}", path)
    if "enum" in schema and not any(_same(value, option) for option in schema["enum"]):
        options = schema["enum"]
        hint = f"only {options[0]!r} is supported" if len(options) == 1 else suggest(value, map(str, options))
        raise UnsupportedFeature(f"'{value}' is not supported", path, hint)
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        if schema.get("additionalProperties", True) is False:
            for key in value:
                if key not in properties:
                    raise UnsupportedFeature(f"'{key}' is not supported", f"{path}.{key}", suggest(key, properties))
        for key in schema.get("required", ()):
            if key not in value:
                raise InvalidContract(f"missing '{key}'", path)
        for key, sub in properties.items():
            if key in value:
                validate(value[key], sub, f"{path}.{key}", defs)
    elif isinstance(value, list):
        low, high = schema.get("minItems"), schema.get("maxItems")
        if low is not None and len(value) < low:
            raise InvalidContract("must be a non-empty list" if low == 1 else f"needs at least {low} items", path)
        if high is not None and len(value) > high:
            raise InvalidContract(f"allows at most {high} items", path)
        if schema.get("uniqueItems"):
            seen = [json.dumps(v, sort_keys=True) for v in value]
            if len(set(seen)) != len(seen):
                raise InvalidContract("items must not repeat", path)
        if "items" in schema:
            for i, item in enumerate(value):
                validate(item, schema["items"], f"{path}[{i}]", defs)
    elif isinstance(value, str) and len(value) < schema.get("minLength", 0):
        raise InvalidContract("must not be empty" if schema["minLength"] == 1 else "is too short", path)


def _types(schema):
    t = schema.get("type", ())
    return (t,) if isinstance(t, str) else tuple(t)


def _is(value, t):
    if t in ("number", "integer") and isinstance(value, bool):
        return False
    if t == "number":
        return isinstance(value, int) or (isinstance(value, float) and math.isfinite(value))
    return {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool,
            "null": type(None)}[t].__instancecheck__(value)


def _same(a, b):
    """Equality that keeps True apart from 1."""
    return type(a) is type(b) and a == b


def _describe(types):
    names = [NAMES[t] for t in types]
    article = "an" if names[0][0] in "aeiou" else "a"
    return f"{article} {names[0]}" if len(names) == 1 else f"a {', '.join(names[:-1])} or {names[-1]}"
