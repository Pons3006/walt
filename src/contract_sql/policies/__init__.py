"""Policies: the protect step's socket. A policy adds conditions that nothing in the form
can remove, such as "this team sees only its own stores". The protect step adds them after
the form is read and lowered, and the verify step checks they are still there at the end.
"""

from dataclasses import dataclass

from ..core.plan_language import Cmp, Col, Lit


class Policy:
    name = None

    def conditions(self, catalog, context) -> tuple:
        """Conditions on base-table columns that every row of the answer must meet."""
        return ()


@dataclass(frozen=True)
class RowFilter:
    """A Policy: only rows whose dimension value is one of `values`, for everyone."""

    name: str
    dimension: str
    values: tuple

    def conditions(self, catalog, context):
        dim = catalog.dimension(self.dimension, f"policy {self.name}")
        return (Cmp("in", Col(dim.table, dim.column), tuple(Lit(v) for v in self.values)),)
