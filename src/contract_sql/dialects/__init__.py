"""Dialects: everything that turns a dialect-free plan into SQL for one database.

    base.py      Dialect: a profile (data, in profiles/*.toml) plus a printer (code)
    adapt.py     the plan rewritten into blocks the dialect can print: every decision
    printer.py   the blocks printed as SQL text: no decisions

Built-in dialects register through entry points; another package publishes its own the
same way, usually as load_dialect("mydb.toml") with `inherits = "ansi"` in the profile.
"""

from .adapt import BUILT_IN_STRATEGIES, CONSTRUCTS, Strategy, adapt, gate
from .base import (ANSI, CAPABILITIES, DUCKDB, FILTER_CLAUSE, GROUPING_SETS, NULLS_ORDERING, POSTGRES, Dialect,
                   load_dialect)
from .printer import Printer


def spell(plan, dialect):
    return dialect.printer(dialect).print(plan)
