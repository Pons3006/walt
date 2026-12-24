"""The built-in rewrite rules. Each one changes how the SQL reads, never its answer, and
the verify step checks the plan again after them."""

from dataclasses import replace

from ..core.plan_language import And, AsReal, AsText, Cmp, Col, Filter, Join, transform
from . import RewriteRule

NULL_KEEPING = (AsText, AsReal)  # wrappers that are NULL exactly when the value inside is


def _column(expr):
    while isinstance(expr, NULL_KEEPING):
        expr = expr.expr
    return expr if isinstance(expr, Col) else None


def _required_tables(condition):
    """Tables a WHERE condition needs a matching row of. A comparison is never true when
    one side is NULL, so comparing a column of T drops every row with no match in T."""
    tables = set()
    for item in condition.items if isinstance(condition, And) else (condition,):
        if isinstance(item, Cmp):
            for side in (item.left, *item.right):
                column = _column(side)
                if column is not None:
                    tables.add(column.table)
    return tables


class InnerJoinWhenFiltered(RewriteRule):
    """LEFT JOIN T becomes JOIN T when the WHERE compares a column of T. The rows a left
    join keeps for a missing match are the rows the comparison drops, so the answer is the
    same, and the SQL says what happens."""

    name = "inner_join_when_filtered"

    def apply(self, plan, query):
        def filter_(block):
            if not isinstance(block, Filter):
                return block
            tables = _required_tables(block.condition)

            def join(b):
                return replace(b, inner=True) if isinstance(b, Join) and b.table in tables and not b.inner else b

            joined = transform(block.input, join) if tables else block.input
            return block if joined is block.input else replace(block, input=joined)

        return transform(plan, filter_)


INNER_JOIN_WHEN_FILTERED = InnerJoinWhenFiltered()
