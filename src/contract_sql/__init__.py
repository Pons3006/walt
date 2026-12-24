"""Compile a query contract into SQL.

    generate_sql(semantic_model, contract, dialect) -> str     dialect: "duckdb", "postgres@13", ...
    compile_contract(...) -> CompileResult with the SQL, the plan and a lineage stamp
"""

from functools import cache

from .compiler import CompileResult, Compiler, Registry
from .core.diagnostics import (AmbiguousJoin, CompilerBug, ContractError, DialectUnsupported, ExtensionConflict,
                               InvalidContract,
                               InvalidModel, NoJoinPath, PlanInvalid, UnknownDialect, UnknownDimension, UnknownMetric,
                               UnsupportedFeature)



@cache
def _standard():
    """Built on first use, so importing the package runs no plug-in code."""
    return Compiler(Registry.standard())


def compile_contract(semantic_model: dict, contract: dict, dialect: str, context=None) -> CompileResult:
    """Compile with the built-in plug-ins. For your own, build a Compiler(Registry...)."""
    return _standard().compile(semantic_model, contract, dialect, context)


def generate_sql(semantic_model: dict, contract: dict, dialect: str) -> str:
    """Pure function: the same arguments always give the same bytes."""
    return _standard().compile(semantic_model, contract, dialect).sql


__all__ = [
    "generate_sql", "compile_contract", "CompileResult", "Compiler", "Registry",
    "ContractError", "AmbiguousJoin", "InvalidContract", "InvalidModel", "NoJoinPath", "UnknownDialect",
    "UnknownDimension", "UnknownMetric", "UnsupportedFeature", "DialectUnsupported", "CompilerBug", "ExtensionConflict", "PlanInvalid",
]
