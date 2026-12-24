"""The printer: the only code that writes SQL text.

It prints blocks and makes no decisions. It never asks what a dialect can do: the adapt
step has already rewritten the plan into blocks this dialect can print, and checked it.
A dialect whose spelling differs subclasses Printer and overrides only the methods it
needs: quote, literal, text, cast or function. Output is built as a list of lines, so
indentation never touches the inside of a string literal.
"""

import math

from ..core.diagnostics import CompilerBug
from ..core.plan_language import (Aggregate, And, Arith, AsReal, AsText, Cmp, Col, Compute, Filter, Func, IfElse, IsNull,
                                  Join, Lit, NullIfZero, Ref, Scan, Sort, UnionAll)

SUBQUERY = "q"


class Printer:
    def __init__(self, dialect):
        self.dialect = dialect

    def print(self, plan):
        return "\n".join(self.relation(plan))

    # Spellings: override these in a dialect's printer

    def quote(self, name):
        q = self.dialect.spelling["quote"]
        return q + name.replace(q, q + q) + q

    def literal(self, value):
        if value is None:
            return "NULL"
        if isinstance(value, bool):
            return self.dialect.spelling["true" if value else "false"]
        if isinstance(value, int):
            return str(value)
        if isinstance(value, float):
            if not math.isfinite(value):
                raise CompilerBug(f"cannot print the number {value}")
            return repr(value)
        return self.text(value)

    def text(self, value):
        return "'" + value.replace("'", "''") + "'"

    def cast(self, sql, logical_type):
        return f"CAST({sql} AS {self.dialect.types[logical_type]})"

    def function(self, name, args):
        return self.dialect.functions[name].format(*args)

    # Expressions

    def expr(self, e, outer=False):
        """`outer` prints input-column references as q."name", for ORDER BY."""
        x = lambda sub: self.expr(sub, outer)  # noqa: E731
        if isinstance(e, Col):
            return f"{self.quote(e.table)}.{self.quote(e.column)}"
        if isinstance(e, Ref):
            return f"{SUBQUERY}.{self.quote(e.name)}" if outer else self.quote(e.name)
        if isinstance(e, Lit):
            return self.literal(e.value)
        if isinstance(e, AsText):
            return self.cast(x(e.expr), "text")
        if isinstance(e, AsReal):
            return self.cast(x(e.expr), "real")
        if isinstance(e, Cmp):
            if e.op == "in":
                return f"{x(e.left)} IN ({', '.join(x(r) for r in e.right)})"
            return f"{x(e.left)} {e.op} {x(e.right[0])}"
        if isinstance(e, And):
            return " AND ".join(x(i) for i in e.items)
        if isinstance(e, Arith):
            operand = lambda o: f"({x(o)})" if isinstance(o, Arith) else x(o)  # noqa: E731
            return f"{operand(e.left)} {e.op} {operand(e.right)}"
        if isinstance(e, NullIfZero):
            return self.function("nullif", [x(e.expr), "0"])
        if isinstance(e, Func):
            return self.function(e.name, [x(a) for a in e.args])
        if isinstance(e, IsNull):
            return f"{x(e.expr)} IS NULL"
        if isinstance(e, IfElse):
            otherwise = "" if e.else_ is None else f" ELSE {x(e.else_)}"
            return f"CASE WHEN {x(e.cond)} THEN {x(e.then)}{otherwise} END"
        raise CompilerBug(f"cannot print expression {type(e).__name__}")

    def measure(self, m):
        sql = self.function(m.agg, [self.expr(m.arg)])
        return sql if m.when is None else f"{sql} FILTER (WHERE {self.expr(m.when)})"

    def sort_key(self, k):
        sql = self.expr(k.expr, outer=True) if k.expr is not None else f"{SUBQUERY}.{self.quote(k.name)}"
        return sql + (" DESC" if k.descending else "") + (f" NULLS {k.nulls.upper()}" if k.nulls else "")

    # Relations

    def relation(self, block):
        if isinstance(block, Compute):
            inner, order = block.input, ()
            if isinstance(inner, Sort):
                inner, order = inner.input, inner.keys
            lines = ["SELECT"] + _items(f"{self.expr(e)} AS {self.quote(a)}" if e != Ref(a) else self.quote(a)
                                        for a, e in block.columns)
            lines += ["FROM ("] + ["  " + line for line in self.relation(inner)] + [f") AS {SUBQUERY}"]
            if order:
                lines.append("ORDER BY " + ", ".join(self.sort_key(k) for k in order))
            return lines
        if isinstance(block, Aggregate):
            return self.aggregate(block)
        if isinstance(block, UnionAll):
            lines = []
            for i, part in enumerate(block.parts):
                lines += (["UNION ALL"] if i else []) + self.relation(part)
            return lines
        raise CompilerBug(f"cannot print {type(block).__name__} at this position")

    def source(self, block):
        """FROM, JOIN and WHERE lines for a Filter, Join or Scan chain."""
        where = None
        if isinstance(block, Filter):
            where, block = block.condition, block.input
        joins = []
        while isinstance(block, Join):
            joins.append(block)
            block = block.input
        if not isinstance(block, Scan):
            raise CompilerBug(f"cannot print {type(block).__name__} as a source")
        lines = [f"FROM {self.quote(block.table)}"]
        for j in reversed(joins):
            kind = "JOIN" if j.inner else "LEFT JOIN"
            lines.append(f"{kind} {self.quote(j.table)} ON {self.expr(j.left)} = {self.expr(j.right)}")
        if where is not None:
            conditions = where.items if isinstance(where, And) else (where,)
            lines += [("WHERE " if i == 0 else "  AND ") + self.expr(c) for i, c in enumerate(conditions)]
        return lines

    def aggregate(self, a):
        keys = [self.expr(e) for _, e in a.keys]
        select = [f"{self.expr(e)} AS {self.quote(alias)}" for alias, e in a.constants]
        if a.grand_total:
            select.insert(0, f"GROUPING({keys[0]}) AS {self.quote(a.total_flag)}")
        select += [f"{k} AS {self.quote(alias)}" for k, (alias, _) in zip(keys, a.keys)]
        select += [f"{self.measure(m)} AS {self.quote(m.alias)}" for m in a.measures]
        lines = ["SELECT"] + _items(select) + self.source(a.input)
        if a.grand_total:
            return lines + [f"GROUP BY GROUPING SETS (({', '.join(keys)}), ())"]
        if keys:
            lines.append("GROUP BY " + ", ".join(keys))
        return lines


def _items(items):
    """Select-list lines: indented, comma after all but the last."""
    items = list(items)
    return [f"  {item}," for item in items[:-1]] + [f"  {items[-1]}"]
