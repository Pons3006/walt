"""Adapt: rewrite a verified plan into blocks one dialect can print. Every decision about
a dialect happens here, so the printer only prints.

1. Names. Base table and column names take the case the engine stores them in.
2. Strategies. Each construct that databases express differently has strategies, tried
   in a fixed order; the first that fits the dialect rewrites the node. Plug-in
   strategies come before the built-in ones. If none fits, the plan is refused by name.
3. Catalog. Every function needs a spelling in the dialect's function catalog, and every
   name must fit the dialect's length limit. Otherwise the plan is refused by name.
4. Gate. The rewritten plan is checked again: types and grain, and that it uses nothing
   the dialect lacks. A failure here is a compiler bug, and no SQL is written.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace

from ..core.checker import verify
from ..core.diagnostics import CompilerBug, DialectUnsupported
from ..core.plan_language import (Aggregate, Arith, AsReal, AsText, Col, Compute, Func, IfElse, IsNull, Join, Lit,
                                  Measure, NullIfZero, Ref, Scan, Sort, SortKey, UnionAll, nodes, transform)
from .base import FILTER_CLAUSE, GROUPING_SETS, NULLS_ORDERING

# Construct -> (which nodes it covers, how a refusal describes it).
CONSTRUCTS = {
    "conditional_measure": (lambda n: isinstance(n, Measure) and n.when is not None, "a filtered measure"),
    "grand_total": (lambda n: isinstance(n, Aggregate) and n.grand_total, "a grand total row"),
    "null_order": (lambda n: isinstance(n, Sort) and any(k.nulls and k.expr is None for k in n.keys),
                   "null placement in a sort"),
    "division": (lambda n: isinstance(n, Arith) and n.op == "/", "division that keeps the fraction"),
}
FOLD = {"lower": str.lower, "upper": str.upper, "preserve": str}


@dataclass(frozen=True)
class Strategy:
    construct: str
    name: str
    needs: tuple = ()  # capabilities the dialect must have
    apply: Callable | None = None  # (node, dialect) -> node; None prints the node as it is
    dialects: tuple = ()  # only for these dialect names; empty means every dialect
    condition: Callable | None = None  # (node, dialect) -> bool, tested after needs

    def fits(self, node, dialect):
        return ((not self.dialects or dialect.name in self.dialects) and all(dialect.has(c) for c in self.needs)
                and (self.condition is None or self.condition(node, dialect)))


def adapt(plan, dialect, strategies):
    """(physical plan, strategies used as 'construct:name')."""
    used = set()

    def rewrite(node):
        node = _fold(node, FOLD[dialect.semantics["identifier_case"]])
        for construct, (covers, description) in CONSTRUCTS.items():
            if covers(node):
                strategy = next((s for s in strategies if s.construct == construct and s.fits(node, dialect)), None)
                if strategy is None:
                    raise DialectUnsupported(f"{description} is not available on {dialect.label}")
                used.add(f"{construct}:{strategy.name}")
                return node if strategy.apply is None else strategy.apply(node, dialect)
        return node

    physical = transform(plan, rewrite)
    every = tuple(nodes(physical))
    _check_catalog(every, dialect)
    gate(physical, dialect, every)
    return physical, tuple(sorted(used))


def gate(plan, dialect, every=None):
    """Refuse, as a compiler bug, a plan this dialect cannot print."""
    for n in every if every is not None else nodes(plan):
        lacking = (isinstance(n, Measure) and n.when is not None and not dialect.has(FILTER_CLAUSE)
                   or isinstance(n, Aggregate) and n.grand_total and not dialect.has(GROUPING_SETS)
                   or isinstance(n, SortKey) and n.nulls and n.expr is None and not dialect.has(NULLS_ORDERING)
                   or isinstance(n, Arith) and n.op == "/" and not _keeps_fraction(n, dialect))
        if lacking:
            raise CompilerBug(f"the plan for {dialect.label} still holds {type(n).__name__} it cannot print: {n}")
    verify(plan)


# Names


def _fold(node, fold):
    if isinstance(node, Col):
        return replace(node, table=fold(node.table), column=fold(node.column))
    if isinstance(node, (Scan, Join)):
        return replace(node, table=fold(node.table))
    return node


# Built-in strategies


def _case_when(m, dialect):
    return replace(m, arg=IfElse(m.when, m.arg), when=None)


def _union_all(a, dialect):
    """The grouped rows, then the total row recomputed from the same base rows."""
    detail = replace(a, grand_total=False, constants=((a.total_flag, Lit(0)),) + a.constants)
    empty = tuple((alias, AsText(Lit(None)) if isinstance(e, AsText) else Lit(None)) for alias, e in a.keys)
    total = replace(a, grand_total=False, keys=(), constants=((a.total_flag, Lit(1)),) + a.constants + empty)
    return UnionAll((detail, total))


def _case_key(sort, dialect):
    """Sort on a null flag first, then on the column, with no NULLS clause."""
    keys = []
    for k in sort.keys:
        if k.nulls and k.expr is None:
            last = k.nulls == "last"
            flag = IfElse(IsNull(Ref(k.name)), Lit(1 if last else 0), Lit(0 if last else 1))
            keys += [SortKey(k.name, None, False, flag), replace(k, nulls=None)]
        else:
            keys.append(k)
    return replace(sort, keys=tuple(keys))


def _fractional(e):
    if isinstance(e, Lit):
        return isinstance(e.value, float)
    if isinstance(e, AsReal):
        return True
    if isinstance(e, Arith):
        return e.op == "/" or _fractional(e.left) or _fractional(e.right)
    return False


def _keeps_fraction(n, dialect):
    return dialect.semantics["integer_division"] == "real" or _fractional(n.left) or _fractional(n.right)


def _as_real(n, dialect):
    return replace(n, left=AsReal(n.left))


BUILT_IN_STRATEGIES = (
    Strategy("conditional_measure", "filter_clause", needs=(FILTER_CLAUSE,)),
    Strategy("conditional_measure", "case_when", apply=_case_when),
    Strategy("grand_total", "grouping_sets", needs=(GROUPING_SETS,)),
    Strategy("grand_total", "union_all", apply=_union_all),
    Strategy("null_order", "nulls_clause", needs=(NULLS_ORDERING,)),
    Strategy("null_order", "case_key", apply=_case_key),
    Strategy("division", "native", condition=_keeps_fraction),
    Strategy("division", "as_real", apply=_as_real),
)


# Catalog


def _check_catalog(every, dialect):
    limit = dialect.semantics["max_identifier_length"]
    for n in every:
        function = (n.agg if isinstance(n, Measure) else "nullif" if isinstance(n, NullIfZero)
                    else n.name if isinstance(n, Func) else None)
        if function is not None and function not in dialect.functions:
            raise DialectUnsupported(f"function '{function}' has no spelling in {dialect.label}",
                                     hint=f"add it to the [functions] of the {dialect.name} profile")
        for name in _names(n):
            if len(name) > limit:
                raise DialectUnsupported(f"name '{name}' is {len(name)} characters; {dialect.label} allows {limit}",
                                         hint="choose a shorter name with 'as' or the column options")


def _names(n):
    if isinstance(n, Col):
        return (n.table, n.column)
    if isinstance(n, (Scan, Join)):
        return (n.table,)
    if isinstance(n, Aggregate):
        return tuple(a for a, _ in n.keys + n.constants) + tuple(m.alias for m in n.measures)
    if isinstance(n, Compute):
        return tuple(a for a, _ in n.columns)
    return ()
