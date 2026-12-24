"""Upgraders: the read step's socket. Each one turns an older form version into the
current one before anything else reads it, so old contracts keep working.

None are needed yet: the form has one version.
"""


class Upgrader:
    name = None

    def applies(self, contract) -> bool:
        """Whether this contract is in the older shape this upgrader knows."""
        return False

    def upgrade(self, contract):
        """A new dict in the current shape. Never change the contract passed in."""
        return contract
