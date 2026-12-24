"""Rewrite rules: the rewrite step's socket. A rule returns a cheaper plan with the same
answer, for example one that reads a summary table instead of the raw facts. The verify
step runs after every rewrite, so a rule cannot drop a policy or change the grain.

None are registered yet.
"""


class RewriteRule:
    name = None

    def apply(self, plan, query):
        """The same plan, or a cheaper one that gives the same rows."""
        return plan
