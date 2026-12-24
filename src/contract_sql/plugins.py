"""The public plug-in contract. Plug-in code imports from here and nowhere else in the
package; everything not exported here may change without notice.

Kinds of plug-in, and the entry-point group an installed package uses for each:

    Extension        contract_sql.extensions        a form field: a package with manifest.toml and extension.py
    Dialect          contract_sql.dialects          a database: a profile (TOML data) plus a Printer
    Strategy         contract_sql.strategies        another way to write one construct, for some dialects
    MeasureKind      contract_sql.measure_kinds     how a kind of number combines into a total
    catalog adapter  contract_sql.catalog_adapters  a function (raw_model, measure_kinds) -> Catalog
    Policy           contract_sql.policies          conditions every answer must meet
    RewriteRule      contract_sql.rewrite_rules     a cheaper plan with the same answer
    Upgrader         contract_sql.upgraders         an older form version to the current one

A plug-in package declares the API it was built for as a dependency range, for example
contract-sql>=1,<2. A manifest on disk states it as `api = 1`.
"""

from .catalog import Catalog, Dimension, Edge, Metric
from .core import PLUGIN_API
from .core.diagnostics import (AmbiguousJoin, ContractError, DialectUnsupported, ExtensionConflict, InvalidContract,
                               InvalidModel, NoJoinPath, UnknownDimension, UnknownMetric, UnsupportedFeature, suggest)
from .core.plan_language import (FUNCTIONS, Aggregate, And, Arith, AsReal, AsText, Cmp, Col, Compute, Filter, Func,
                                 IfElse, IsNull, Join, Lit, Measure, NullIfZero, PlanBuilder, Ref, Scan, Sort, SortKey,
                                 UnionAll, conjoin, nodes, transform, walk)
from .dialects import (ANSI, CAPABILITIES, CONSTRUCTS, DUCKDB, FILTER_CLAUSE, GROUPING_SETS, NULLS_ORDERING, POSTGRES,
                       Dialect, Printer, Strategy, load_dialect)
from .extensions.base import Extension, Manifest
from .measures import MeasureKind
from .policies import Policy, RowFilter
from .rewrites import RewriteRule
from .upgraders import Upgrader

__all__ = [
    "PLUGIN_API",
    "Extension", "Manifest", "MeasureKind",
    "Dialect", "load_dialect", "Printer", "Strategy", "CONSTRUCTS", "ANSI", "DUCKDB", "POSTGRES",
    "CAPABILITIES", "FILTER_CLAUSE", "GROUPING_SETS", "NULLS_ORDERING",
    "Policy", "RowFilter", "RewriteRule", "Upgrader", "Catalog", "Metric", "Dimension", "Edge",
    "PlanBuilder", "Scan", "Join", "Filter", "Measure", "Aggregate", "SortKey", "Sort", "Compute",
    "UnionAll", "Col", "Ref", "Lit", "AsText", "AsReal", "Cmp", "And", "Arith", "NullIfZero", "IfElse", "IsNull",
    "Func", "FUNCTIONS", "conjoin", "walk", "nodes", "transform",
    "ContractError", "InvalidContract", "InvalidModel", "UnknownMetric", "UnknownDimension", "UnsupportedFeature",
    "NoJoinPath", "AmbiguousJoin", "DialectUnsupported", "ExtensionConflict", "suggest",
]
