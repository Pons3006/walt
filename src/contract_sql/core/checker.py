"""The type and grain checker, run on every plan before any SQL is spelled: once on the
plan the extensions built, and again after the adapt step rewrote it for a dialect.

Grain is the set of columns that make a row unique. A join that would multiply rows,
a reference to a column that does not exist, or arithmetic on text is a compiler bug,
and the plan is refused instead of spelled.
"""

from dataclasses import dataclass

from .plan_language import (FUNCTIONS, Aggregate, And, Arith, AsReal, AsText, Cmp, Col, Compute, Filter, Func, IfElse,
                            IsNull, Join, Lit, NullIfZero, Ref, Scan, Sort, UnionAll, walk)
from .diagnostics import PlanInvalid

GRAIN_KEEPING = ("many_to_one", "one_to_one")
AGGREGATIONS = ("sum", "count_distinct")


@dataclass(frozen=True)
class Schema:
    columns: dict  # output name -> "text", "number", "bool" or "unknown"
    grain: tuple  # what one row stands for
    tables: frozenset  # base tables visible to expressions


def verify(plan):
    return _relation(plan)


def _relation(block):
    if isinstance(block, Scan):
        return Schema({}, (f"one {block.table} row",), frozenset({block.table}))
    if isinstance(block, Join):
        inner = _relation(block.input)
        if block.cardinality not in GRAIN_KEEPING:
            raise PlanInvalid(f"join to '{block.table}' is {block.cardinality} and would change the grain {inner.grain}")
        if block.left.table not in inner.tables:
            raise PlanInvalid(f"join to '{block.table}' starts from '{block.left.table}', which is not joined yet")
        return Schema(inner.columns, inner.grain, inner.tables | {block.table})
    if isinstance(block, Filter):
        inner = _relation(block.input)
        _expect(_type(block.condition, inner), "bool", "filter condition")
        return inner
    if isinstance(block, Aggregate):
        inner = _relation(block.input)
        columns = {block.total_flag: "number"} if block.grand_total else {}
        for alias, expr in block.constants:
            columns[alias] = _type(expr, inner)
        for alias, expr in block.keys:
            columns[alias] = _type(expr, inner)
        for m in block.measures:
            if m.agg not in AGGREGATIONS:
                raise PlanInvalid(f"measure '{m.alias}' uses unknown aggregation '{m.agg}'")
            _type(m.arg, inner)
            if m.when is not None:
                _expect(_type(m.when, inner), "bool", f"condition of measure '{m.alias}'")
            columns[m.alias] = "number"
        if block.grand_total and not block.keys:
            raise PlanInvalid("a grand total needs at least one key")
        grain = tuple(alias for alias, _ in block.keys) or ("one row",)
        return Schema(columns, grain, frozenset())
    if isinstance(block, UnionAll):
        parts = [_relation(p) for p in block.parts]
        names = [list(p.columns) for p in parts]
        if len(parts) < 2 or any(n != names[0] for n in names):
            raise PlanInvalid(f"union parts must have the same columns, got {names}")
        return Schema(parts[0].columns, ("one row per part row",), frozenset())
    if isinstance(block, Sort):
        inner = _relation(block.input)
        for key in block.keys:
            if key.name not in inner.columns:
                raise PlanInvalid(f"sort key '{key.name}' is not a column of its input")
            if key.expr is not None:
                _type(key.expr, inner)
            if key.nulls not in ("first", "last", None):
                raise PlanInvalid(f"sort key '{key.name}' has unknown null placement {key.nulls!r}")
        return inner
    if isinstance(block, Compute):
        inner = _relation(block.input)
        columns = {}
        for alias, expr in block.columns:
            if alias in columns:
                raise PlanInvalid(f"output column '{alias}' appears twice")
            columns[alias] = _type(expr, inner)
        return Schema(columns, inner.grain, frozenset())
    raise PlanInvalid(f"unknown block {type(block).__name__}")


def _type(expr, schema):
    for node in walk(expr):
        if isinstance(node, Col) and node.table not in schema.tables:
            raise PlanInvalid(f"column '{node.table}.{node.column}' is used where '{node.table}' is not joined")
        if isinstance(node, Ref) and node.name not in schema.columns:
            raise PlanInvalid(f"reference to '{node.name}', which its input does not have")
    if isinstance(expr, Col):
        return "unknown"  # the semantic model declares no column types
    if isinstance(expr, Ref):
        return schema.columns[expr.name]
    if isinstance(expr, Lit):
        if expr.value is None:
            return "unknown"
        return "bool" if isinstance(expr.value, bool) else "text" if isinstance(expr.value, str) else "number"
    if isinstance(expr, AsText):
        return "text"
    if isinstance(expr, (Cmp, And, IsNull)):
        return "bool"
    if isinstance(expr, Func):
        if expr.name not in FUNCTIONS or len(expr.args) != FUNCTIONS[expr.name][0]:
            raise PlanInvalid(f"unknown function {expr.name} with {len(expr.args)} arguments")
        for a in expr.args:
            _type(a, schema)
        return FUNCTIONS[expr.name][1]
    if isinstance(expr, (Arith, NullIfZero, AsReal)):
        operands = (expr.left, expr.right) if isinstance(expr, Arith) else (expr.expr,)
        for operand in operands:
            if _type(operand, schema) == "text":
                raise PlanInvalid("arithmetic on a text value")
        return "number"
    if isinstance(expr, IfElse):
        _expect(_type(expr.cond, schema), "bool", "IfElse condition")
        then = _type(expr.then, schema)
        if expr.else_ is None:
            return then
        return then if then == _type(expr.else_, schema) else "unknown"
    raise PlanInvalid(f"unknown expression {type(expr).__name__}")


def _expect(actual, wanted, what):
    if actual != wanted:
        raise PlanInvalid(f"{what} is {actual}, expected {wanted}")


def require(plan, conditions):
    """Refuse the plan unless every condition is still in the WHERE under its aggregate."""
    while isinstance(plan, (Compute, Sort)):
        plan = plan.input
    where = plan.input.condition if isinstance(plan, Aggregate) and isinstance(plan.input, Filter) else None
    present = () if where is None else where.items if isinstance(where, And) else (where,)
    for condition in conditions:
        if condition not in present:
            raise PlanInvalid(f"a policy condition is missing from the plan: {condition}")
