"""Rewrite rules: the rewrite step's socket. A rule returns a cheaper plan with the same
answer, for example one that reads a summary table instead of the raw facts. The verify
step runs after every rewrite, so a rule cannot break the types or change the grain.

The built-in rules are in built_in.py. They change how the SQL reads, never its answer.
"""


class RewriteRule:
    name = None

    def apply(self, plan, query):
        """The same plan, or a cheaper one that gives the same rows."""
        return plan
