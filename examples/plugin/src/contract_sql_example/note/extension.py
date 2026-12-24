"""Extension: `note`, one constant text column on every row."""

from contract_sql.plugins import Extension, Lit


class Note(Extension):
    def lower(self, spec, query, builder):
        if spec is not None:
            builder.columns.append((self.options["column"], Lit(spec), self.key))


EXTENSION = Note
