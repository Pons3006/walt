"""The plan language: the building blocks every contract feature lowers to.

Nothing past the lower step knows a feature name. The verify step and the dialect
layer only ever see these blocks, so a new feature never touches them.

Expressions describe values. Relations describe row sets, nested from the inside out:
Compute(Sort(Aggregate(Filter(Join(Scan))))).

Every block states its meaning in full and never relies on a database default: a sort
key names where nulls go, and "/" always keeps the fraction. The adapt step then rewrites
the plan into blocks one dialect can print, using UnionAll, IsNull and AsReal where a
database lacks the direct form.
"""

from dataclasses import dataclass, fields, is_dataclass, replace
from functools import cache

# Scalar functions a plan may call, with their argument count and result type. Each
# dialect spells them in its function catalog, or the adapt step refuses the plan.
FUNCTIONS = {"date_trunc_month": (1, "unknown")}

# Expressions


@dataclass(frozen=True)
class Col:
    """A column of a base table."""

    table: str
    column: str


@dataclass(frozen=True)
class Ref:
    """A column of the input relation, by its output name."""

    name: str


@dataclass(frozen=True)
class Lit:
    value: object  # str, int, float, bool, or None for NULL


@dataclass(frozen=True)
class AsText:
    expr: object


@dataclass(frozen=True)
class AsReal:
    """The value as a fractional number, so a division keeps its fraction."""

    expr: object


@dataclass(frozen=True)
class Cmp:
    op: str  # "=", "<>", "<", "<=", ">", ">=", "in"
    left: object
    right: tuple  # one expression, or several for "in"


@dataclass(frozen=True)
class And:
    items: tuple


@dataclass(frozen=True)
class Arith:
    op: str  # "+", "-", "*", "/"; "/" always keeps the fraction
    left: object
    right: object


@dataclass(frozen=True)
class NullIfZero:
    expr: object


@dataclass(frozen=True)
class IfElse:
    cond: object
    then: object
    else_: object = None  # None: NULL when the condition fails


@dataclass(frozen=True)
class IsNull:
    expr: object


@dataclass(frozen=True)
class Func:
    """A call to one of FUNCTIONS."""

    name: str
    args: tuple


def conjoin(*conditions):
    """AND together the conditions that are not None."""
    items = []
    for c in conditions:
        if c is None:
            continue
        items.extend(c.items if isinstance(c, And) else (c,))
    if not items:
        return None
    return items[0] if len(items) == 1 else And(tuple(items))


def walk(expr):
    """Every sub-expression, depth first, including expr itself."""
    yield expr
    if isinstance(expr, (AsText, AsReal, NullIfZero, IsNull)):
        yield from walk(expr.expr)
    elif isinstance(expr, Func):
        for a in expr.args:
            yield from walk(a)
    elif isinstance(expr, Cmp):
        yield from walk(expr.left)
        for r in expr.right:
            yield from walk(r)
    elif isinstance(expr, And):
        for item in expr.items:
            yield from walk(item)
    elif isinstance(expr, Arith):
        yield from walk(expr.left)
        yield from walk(expr.right)
    elif isinstance(expr, IfElse):
        yield from walk(expr.cond)
        yield from walk(expr.then)
        if expr.else_ is not None:
            yield from walk(expr.else_)


def transform(node, fn):
    """Rebuild a plan bottom up, passing every block and expression through fn. A node
    whose parts are unchanged is passed on as it is, not copied."""
    if isinstance(node, tuple):
        new = tuple(transform(x, fn) for x in node)
        return node if all(a is b for a, b in zip(new, node)) else new
    names = _fields(type(node))
    if names is None:
        return node
    changes = {}
    for name in names:
        old = getattr(node, name)
        new = transform(old, fn)
        if new is not old:
            changes[name] = new
    return fn(replace(node, **changes) if changes else node)


def nodes(node):
    """Every block and expression in a plan, outermost first."""
    if isinstance(node, tuple):
        for x in node:
            yield from nodes(x)
        return
    names = _fields(type(node))
    if names is not None:
        yield node
        for name in names:
            yield from nodes(getattr(node, name))


@cache
def _fields(cls):
    return tuple(f.name for f in fields(cls)) if is_dataclass(cls) else None


# Relations


@dataclass(frozen=True)
class Scan:
    table: str


@dataclass(frozen=True)
class Join:
    """Attach `table` to every input row. Input rows with no match are kept (a left join),
    unless `inner` is set, which a rewrite does only when a filter drops those rows anyway."""

    input: object
    table: str
    left: Col
    right: Col
    cardinality: str
    inner: bool = False


@dataclass(frozen=True)
class Filter:
    input: object
    condition: object


@dataclass(frozen=True)
class Measure:
    alias: str
    agg: str  # "sum" or "count_distinct"
    arg: object
    when: object = None  # only rows meeting this condition count


@dataclass(frozen=True)
class Aggregate:
    """One row per distinct key. With grand_total, one more row over all input rows,
    recomputed from the input, and a `total_flag` column that is 1 on that row only."""

    input: object
    keys: tuple  # (alias, expression) pairs
    measures: tuple
    grand_total: bool = False
    total_flag: str = "_grp"
    constants: tuple = ()  # (alias, expression) pairs selected before the keys, not grouped on


@dataclass(frozen=True)
class UnionAll:
    """The rows of every part, which all have the same columns in the same order."""

    parts: tuple


@dataclass(frozen=True)
class SortKey:
    name: str
    nulls: str | None = "last"  # "first" or "last"; None only for a column that is never null
    descending: bool = False
    expr: object = None  # sort on this expression of the input instead of the named column


@dataclass(frozen=True)
class Sort:
    input: object
    keys: tuple


@dataclass(frozen=True)
class Compute:
    """The output columns, computed row by row from the input."""

    input: object
    columns: tuple  # (alias, expression) pairs
