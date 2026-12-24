"""The lineage stamp: enough to trace any past answer to the inputs and code that produced it."""

import hashlib
import json


def stamp(version, dialect, extensions, contract, semantic_model, model_format, policies, rewrites, strategies):
    return {
        "compiler": version,
        "dialect": dialect.label,
        "dialect_sha256": dialect.fingerprint,
        "strategies": list(strategies),
        "contract_sha256": _digest(contract),
        "model_sha256": _digest(semantic_model),
        "model_format": model_format,
        "extensions": {e.key: e.version for e in extensions},
        "options": {e.key: e.options for e in extensions if e.options},
        "policies": list(policies),
        "rewrites": list(rewrites),
    }


def _digest(value):
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()
